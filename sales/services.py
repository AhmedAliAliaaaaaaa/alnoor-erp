from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from core.services import audit, next_doc
from inventory.services import available_qty, deliver_stock

from .models import (
    Delivery,
    DeliveryLine,
    Invoice,
    InvoiceLine,
    Quote,
    QuoteLine,
    SalesOrder,
    SalesOrderLine,
)

MONEY = Decimal("0.01")


def _dec(value):
    return Decimal(str(value or 0))


def money(value):
    return _dec(value).quantize(MONEY, rounding=ROUND_HALF_UP)


def recalculate_quote(quote):
    subtotal = Decimal("0")
    tax = Decimal("0")
    for line in quote.lines.all():
        line.line_total = money(_dec(line.quantity) * _dec(line.unit_price) - _dec(line.discount))
        line.save(update_fields=["line_total"])
        subtotal += line.line_total
        tax += line.line_total * _dec(line.tax_rate) / Decimal("100")
    quote.subtotal = money(subtotal)
    quote.tax = money(tax)
    quote.total = money(quote.subtotal + quote.tax)
    quote.save(update_fields=["subtotal", "tax", "total"])
    return quote


def recalculate_order(order):
    subtotal = Decimal("0")
    tax = Decimal("0")
    for line in order.lines.all():
        line.line_total = money(_dec(line.quantity) * _dec(line.unit_price) - _dec(line.discount))
        line.save(update_fields=["line_total"])
        subtotal += line.line_total
        tax += line.line_total * _dec(line.tax_rate) / Decimal("100")
    order.subtotal = money(subtotal)
    order.tax = money(tax)
    order.total = money(order.subtotal + order.tax)
    order.save(update_fields=["subtotal", "tax", "total"])
    return order


@transaction.atomic
def create_quote(*, customer, date, valid_until, notes, lines, user):
    if not lines:
        raise ValidationError("أضف بنداً واحداً على الأقل لعرض السعر.")
    quote = Quote.objects.create(
        number=next_doc("quote", "quote_prefix"),
        customer=customer,
        date=date,
        valid_until=valid_until,
        notes=notes,
        status=Quote.STATUS_DRAFT,
        created_by=user,
    )
    for line in lines:
        if _dec(line["quantity"]) <= 0:
            raise ValidationError("كمية البند يجب أن تكون أكبر من صفر.")
        QuoteLine.objects.create(
            quote=quote,
            product=line["product"],
            description=line.get("description", ""),
            quantity=_dec(line["quantity"]),
            unit_price=_dec(line["unit_price"]),
            discount=_dec(line.get("discount")),
            tax_rate=_dec(line.get("tax_rate")),
        )
    recalculate_quote(quote)
    audit(user, "إنشاء عرض سعر", quote, f"عرض {quote.number} للعميل {customer.name}")
    return quote


@transaction.atomic
def convert_quote_to_order(quote, user):
    if quote.status == Quote.STATUS_ACCEPTED:
        raise ValidationError("تم تحويل هذا العرض إلى أمر بيع مسبقاً.")
    if quote.orders.exists():
        raise ValidationError("يوجد أمر بيع مرتبط بهذا العرض مسبقاً.")
    order = SalesOrder.objects.create(
        number=next_doc("order", "order_prefix"),
        customer=quote.customer,
        quote=quote,
        date=timezone.localdate(),
        status=SalesOrder.STATUS_DRAFT,
        notes=quote.notes,
        created_by=user,
    )
    for line in quote.lines.all():
        SalesOrderLine.objects.create(
            order=order,
            product=line.product,
            description=line.description,
            quantity=line.quantity,
            unit_price=line.unit_price,
            discount=line.discount,
            tax_rate=line.tax_rate,
            line_total=line.line_total,
        )
    recalculate_order(order)
    quote.status = Quote.STATUS_ACCEPTED
    quote.save(update_fields=["status"])
    audit(user, "تحويل عرض إلى أمر بيع", order, f"من العرض {quote.number}")
    return order


def credit_warning(customer, extra_amount):
    if customer.credit_limit <= 0:
        return None
    projected = customer.open_balance + _dec(extra_amount)
    if projected > customer.credit_limit:
        return (
            f"تنبيه: الرصيد المستحق للعميل بعد هذا المستند سيصبح {money(projected)} "
            f"ويتجاوز حد الائتمان {money(customer.credit_limit)}."
        )
    return None


@transaction.atomic
def confirm_order(order, user, allow_shortage=False):
    if order.status != SalesOrder.STATUS_DRAFT:
        raise ValidationError("لا يمكن تأكيد أمر بهذه الحالة.")
    shortages = []
    for line in order.lines.select_related("product"):
        available = available_qty(line.product)
        if available is not None and line.quantity > available:
            shortages.append(
                {
                    "product": line.product.name,
                    "requested": line.quantity,
                    "available": available,
                }
            )
    if shortages and not allow_shortage:
        details = "، ".join(
            f"{s['product']}: مطلوب {s['requested']} والمتاح {s['available']}" for s in shortages
        )
        raise ValidationError(
            "المخزون غير كافٍ لتأكيد الأمر. يمكنك التسليم الجزئي أو تأجيل الباقي. " + details
        )
    order.status = SalesOrder.STATUS_CONFIRMED
    order.confirmed_by = user
    order.confirmed_at = timezone.now()
    order.save(update_fields=["status", "confirmed_by", "confirmed_at"])
    audit(user, "تأكيد أمر بيع", order, f"الأمر {order.number} للعميل {order.customer.name}")
    return shortages


@transaction.atomic
def deliver_order(order, warehouse, quantities, user, date=None, notes=""):
    if order.status not in (SalesOrder.STATUS_CONFIRMED, SalesOrder.STATUS_PARTIAL):
        raise ValidationError("لا يمكن التسليم لأمر غير مؤكد.")
    date = date or timezone.localdate()
    delivery = Delivery.objects.create(
        number=next_doc("delivery", "delivery_prefix"),
        order=order,
        warehouse=warehouse,
        date=date,
        notes=notes,
        created_by=user,
    )
    delivered_any = False
    cogs = Decimal("0")
    for line in order.lines.select_related("product"):
        raw_qty = quantities.get(line.pk) or quantities.get(str(line.pk)) or 0
        quantity = _dec(raw_qty)
        if quantity <= 0:
            continue
        if quantity > line.remaining_delivery:
            raise ValidationError(
                f"الكمية المسلّمة من «{line.product.name}» أكبر من المتبقي ({line.remaining_delivery})."
            )
        DeliveryLine.objects.create(
            delivery=delivery,
            order_line=line,
            product=line.product,
            quantity=quantity,
        )
        if not line.product.is_service:
            deliver_stock(
                product=line.product,
                warehouse=warehouse,
                quantity=quantity,
                reason=f"تسليم أمر بيع {order.number}",
                source_type="delivery",
                source_id=delivery.pk,
                source_number=delivery.number,
                user=user,
            )
            cogs += quantity * line.product.cost_price
        line.delivered_qty = line.delivered_qty + quantity
        line.save(update_fields=["delivered_qty"])
        delivered_any = True
    if not delivered_any:
        raise ValidationError("أدخل كمية مسلّمة لبند واحد على الأقل.")

    if all(line.delivered_qty >= line.quantity for line in order.lines.all()):
        order.status = SalesOrder.STATUS_DELIVERED
    else:
        order.status = SalesOrder.STATUS_PARTIAL
    order.save(update_fields=["status"])

    if cogs > 0:
        from accounting.services import post_entry

        post_entry(
            date=date,
            description=f"تكلفة البضاعة المسلّمة - {order.number}",
            lines=[
                {"account": "5100", "debit": money(cogs), "credit": 0, "description": order.number},
                {"account": "1300", "debit": 0, "credit": money(cogs), "description": order.number},
            ],
            reference_type="delivery",
            reference_id=delivery.pk,
            reference_number=delivery.number,
            user=user,
        )
    audit(user, "تسليم أمر بيع", delivery, f"تسليم {delivery.number} من الأمر {order.number}")
    return delivery


@transaction.atomic
def invoice_order(order, user, date=None):
    if order.status not in (
        SalesOrder.STATUS_CONFIRMED,
        SalesOrder.STATUS_PARTIAL,
        SalesOrder.STATUS_DELIVERED,
    ):
        raise ValidationError("لا يمكن إصدار فاتورة لأمر غير مؤكد.")
    lines = [line for line in order.lines.select_related("product") if line.remaining_invoice > 0]
    if not lines:
        raise ValidationError("لا توجد كميات مسلّمة غير مفوترة لإصدار فاتورة.")
    date = date or timezone.localdate()
    due_date = date + timedelta(days=order.customer.payment_terms_days)
    invoice = Invoice.objects.create(
        number=next_doc("invoice", "invoice_prefix"),
        customer=order.customer,
        order=order,
        date=date,
        due_date=due_date,
        status=Invoice.STATUS_UNPAID,
        created_by=user,
    )
    subtotal = Decimal("0")
    tax = Decimal("0")
    for line in lines:
        quantity = line.remaining_invoice
        net = money(quantity * line.unit_price)
        InvoiceLine.objects.create(
            invoice=invoice,
            product=line.product,
            description=line.description,
            quantity=quantity,
            unit_price=line.unit_price,
            tax_rate=line.tax_rate,
            line_total=net,
        )
        subtotal += net
        tax += net * line.tax_rate / Decimal("100")
        line.invoiced_qty = line.invoiced_qty + quantity
        line.save(update_fields=["invoiced_qty"])
    invoice.subtotal = money(subtotal)
    invoice.tax = money(tax)
    invoice.total = money(invoice.subtotal + invoice.tax)
    invoice.save(update_fields=["subtotal", "tax", "total"])

    from accounting.services import post_entry

    entry = post_entry(
        date=date,
        description=f"فاتورة بيع {invoice.number} - {invoice.customer.name}",
        lines=[
            {"account": "1200", "debit": invoice.total, "credit": 0, "description": invoice.number},
            {"account": "4100", "debit": 0, "credit": invoice.subtotal, "description": invoice.number},
            {"account": "2200", "debit": 0, "credit": invoice.tax, "description": "ضريبة مبيعات"},
        ],
        reference_type="sales_invoice",
        reference_id=invoice.pk,
        reference_number=invoice.number,
        user=user,
    )
    invoice.journal_entry = entry
    invoice.save(update_fields=["journal_entry"])
    audit(user, "إصدار فاتورة بيع", invoice, f"فاتورة {invoice.number} بمبلغ {invoice.total}")
    return invoice


def apply_invoice_payment(invoice_id, amount):
    invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
    if invoice.status == Invoice.STATUS_VOID:
        raise ValidationError("لا يمكن تسجيل دفعة على فاتورة ملغاة.")
    amount = _dec(amount)
    invoice.paid_amount = min(invoice.paid_amount + amount, invoice.total)
    if invoice.paid_amount <= 0:
        invoice.status = Invoice.STATUS_UNPAID
    elif invoice.paid_amount < invoice.total:
        invoice.status = Invoice.STATUS_PARTIAL
    else:
        invoice.status = Invoice.STATUS_PAID
    invoice.save(update_fields=["paid_amount", "status"])
    return invoice


@transaction.atomic
def cancel_order(order, user):
    if order.deliveries.exists():
        raise ValidationError("لا يمكن إلغاء أمر تم تسليم أي كمية منه (SAL-08).")
    if order.invoices.exists():
        raise ValidationError("لا يمكن إلغاء أمر له فاتورة صادرة.")
    if order.status not in (SalesOrder.STATUS_DRAFT, SalesOrder.STATUS_CONFIRMED):
        raise ValidationError("حالة الأمر لا تسمح بالإلغاء.")
    order.status = SalesOrder.STATUS_CANCELLED
    order.save(update_fields=["status"])
    audit(user, "إلغاء أمر بيع", order, f"إلغاء الأمر {order.number}")


def customer_statement(customer):
    invoices = customer.invoices.exclude(status=Invoice.STATUS_VOID).order_by("date", "pk")
    from accounting.models import Payment

    payments = Payment.objects.filter(
        payment_type=Payment.TYPE_CUSTOMER, party_id=customer.pk
    ).order_by("date", "pk")
    entries = []
    for invoice in invoices:
        entries.append(
            {
                "date": invoice.date,
                "type": "فاتورة",
                "number": invoice.number,
                "debit": invoice.total,
                "credit": Decimal("0"),
                "reference": invoice,
            }
        )
    for payment in payments:
        entries.append(
            {
                "date": payment.date,
                "type": "دفعة",
                "number": payment.number,
                "debit": Decimal("0"),
                "credit": payment.amount,
                "reference": payment,
            }
        )
    entries.sort(key=lambda item: (item["date"], item["number"]))
    running = Decimal("0")
    for entry in entries:
        running += entry["debit"] - entry["credit"]
        entry["balance"] = running
    return entries, customer.open_balance


def sales_summary(date_from, date_to):
    invoices = Invoice.objects.filter(
        status__in=[Invoice.STATUS_UNPAID, Invoice.STATUS_PARTIAL, Invoice.STATUS_PAID],
        date__gte=date_from,
        date__lte=date_to,
    )
    totals = invoices.aggregate(subtotal=Sum("subtotal"), tax=Sum("tax"), total=Sum("total"))
    by_customer = (
        invoices.values("customer__name")
        .annotate(total=Sum("total"))
        .order_by("-total")
    )
    by_product = (
        InvoiceLine.objects.filter(invoice__in=invoices)
        .values("product__name")
        .annotate(quantity=Sum("quantity"), total=Sum("line_total"))
        .order_by("-total")
    )
    return {
        "count": invoices.count(),
        "subtotal": totals["subtotal"] or Decimal("0"),
        "tax": totals["tax"] or Decimal("0"),
        "total": totals["total"] or Decimal("0"),
        "by_customer": by_customer,
        "by_product": by_product,
        "invoices": invoices,
    }
