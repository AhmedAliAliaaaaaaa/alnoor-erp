from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.models import CompanySettings
from core.services import audit, next_doc
from inventory.services import low_stock_products, receive_stock

from .models import (
    GoodsReceipt,
    GoodsReceiptLine,
    PurchaseOrder,
    PurchaseOrderLine,
    SupplierBill,
    SupplierBillLine,
    SupplierProduct,
)

MONEY = Decimal("0.01")


def _dec(value):
    return Decimal(str(value or 0))


def money(value):
    return _dec(value).quantize(MONEY, rounding=ROUND_HALF_UP)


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
def create_purchase_order(*, supplier, date, notes, lines, user):
    if not lines:
        raise ValidationError("أضف بنداً واحداً على الأقل لأمر الشراء.")
    order = PurchaseOrder.objects.create(
        number=next_doc("purchase_order", "po_prefix"),
        supplier=supplier,
        date=date,
        notes=notes,
        status=PurchaseOrder.STATUS_DRAFT,
        created_by=user,
    )
    for line in lines:
        if _dec(line["quantity"]) <= 0:
            raise ValidationError("كمية البند يجب أن تكون أكبر من صفر.")
        PurchaseOrderLine.objects.create(
            order=order,
            product=line["product"],
            description=line.get("description", ""),
            quantity=_dec(line["quantity"]),
            unit_price=_dec(line["unit_price"]),
            discount=_dec(line.get("discount")),
            tax_rate=_dec(line.get("tax_rate")),
        )
    recalculate_order(order)
    threshold = CompanySettings.get().po_approval_threshold
    order.requires_approval = order.total >= threshold
    order.save(update_fields=["requires_approval"])
    audit(user, "إنشاء أمر شراء", order, f"أمر {order.number} للمورد {supplier.name}")
    return order


@transaction.atomic
def submit_purchase_order(order, user):
    if order.status != PurchaseOrder.STATUS_DRAFT:
        raise ValidationError("لا يمكن إرسال أمر بهذه الحالة.")
    threshold = CompanySettings.get().po_approval_threshold
    if order.total >= threshold:
        order.status = PurchaseOrder.STATUS_PENDING
        order.requires_approval = True
        order.save(update_fields=["status", "requires_approval"])
        audit(user, "إرسال أمر شراء للاعتماد", order, f"يتجاوز الحد {threshold}")
    else:
        order.status = PurchaseOrder.STATUS_APPROVED
        order.approved_by = user
        order.approved_at = timezone.now()
        order.save(update_fields=["status", "approved_by", "approved_at"])
        audit(user, "اعتماد تلقائي لأمر شراء", order, f"دون حد الاعتماد {threshold}")
    return order


@transaction.atomic
def approve_purchase_order(order, user):
    if order.status != PurchaseOrder.STATUS_PENDING:
        raise ValidationError("هذا الأمر ليس بانتظار الاعتماد.")
    if order.created_by_id == user.pk:
        raise ValidationError("لا يمكن لمنشئ أمر الشراء اعتماد أمره بنفسه (PUR-03).")
    order.status = PurchaseOrder.STATUS_APPROVED
    order.approved_by = user
    order.approved_at = timezone.now()
    order.save(update_fields=["status", "approved_by", "approved_at"])
    audit(user, "اعتماد أمر شراء", order, f"اعتماد الأمر {order.number}")
    return order


@transaction.atomic
def receive_goods(order, warehouse, quantities, user, date=None, notes=""):
    if order.status not in (
        PurchaseOrder.STATUS_APPROVED,
        PurchaseOrder.STATUS_SENT,
        PurchaseOrder.STATUS_PARTIAL,
    ):
        raise ValidationError("لا يمكن الاستلام لأمر غير معتمد.")
    date = date or timezone.localdate()
    receipt = GoodsReceipt.objects.create(
        number=next_doc("goods_receipt", "receipt_prefix"),
        order=order,
        warehouse=warehouse,
        date=date,
        notes=notes,
        created_by=user,
    )
    received_any = False
    for line in order.lines.select_related("product"):
        raw_qty = quantities.get(line.pk) or quantities.get(str(line.pk)) or 0
        quantity = _dec(raw_qty)
        if quantity <= 0:
            continue
        if quantity > line.remaining_receipt:
            raise ValidationError(
                f"الكمية المستلمة من «{line.product.name}» أكبر من المتبقي ({line.remaining_receipt})."
            )
        GoodsReceiptLine.objects.create(
            receipt=receipt,
            order_line=line,
            product=line.product,
            quantity=quantity,
        )
        receive_stock(
            product=line.product,
            warehouse=warehouse,
            quantity=quantity,
            unit_cost=line.unit_price,
            reason=f"استلام أمر شراء {order.number}",
            source_type="goods_receipt",
            source_id=receipt.pk,
            source_number=receipt.number,
            user=user,
        )
        line.received_qty = line.received_qty + quantity
        line.save(update_fields=["received_qty"])
        received_any = True
    if not received_any:
        raise ValidationError("أدخل كمية مستلمة لبند واحد على الأقل.")
    if all(line.received_qty >= line.quantity for line in order.lines.all()):
        order.status = PurchaseOrder.STATUS_RECEIVED
    else:
        order.status = PurchaseOrder.STATUS_PARTIAL
    order.save(update_fields=["status"])
    audit(user, "استلام بضاعة", receipt, f"محضر {receipt.number} من الأمر {order.number}")
    return receipt


@transaction.atomic
def create_supplier_bill(order, user, date=None):
    if order.status not in (
        PurchaseOrder.STATUS_APPROVED,
        PurchaseOrder.STATUS_SENT,
        PurchaseOrder.STATUS_PARTIAL,
        PurchaseOrder.STATUS_RECEIVED,
    ):
        raise ValidationError("لا يمكن إصدار فاتورة مورد لأمر غير معتمد.")
    lines = [line for line in order.lines.select_related("product") if line.remaining_bill > 0]
    if not lines:
        raise ValidationError("لا توجد كميات مستلمة غير مفوترة لإصدار فاتورة المورد.")
    date = date or timezone.localdate()
    due_date = date + timedelta(days=order.supplier.payment_terms_days)
    bill = SupplierBill.objects.create(
        number=next_doc("supplier_bill", "bill_prefix"),
        supplier=order.supplier,
        order=order,
        date=date,
        due_date=due_date,
        status=SupplierBill.STATUS_UNPAID,
        created_by=user,
    )
    subtotal = Decimal("0")
    tax = Decimal("0")
    for line in lines:
        quantity = line.remaining_bill
        net = money(quantity * line.unit_price)
        SupplierBillLine.objects.create(
            bill=bill,
            product=line.product,
            description=line.description,
            quantity=quantity,
            unit_price=line.unit_price,
            tax_rate=line.tax_rate,
            line_total=net,
        )
        subtotal += net
        tax += net * line.tax_rate / Decimal("100")
        line.billed_qty = line.billed_qty + quantity
        line.save(update_fields=["billed_qty"])
    bill.subtotal = money(subtotal)
    bill.tax = money(tax)
    bill.total = money(bill.subtotal + bill.tax)
    bill.save(update_fields=["subtotal", "tax", "total"])

    from accounting.services import post_entry

    entry = post_entry(
        date=date,
        description=f"فاتورة مورد {bill.number} - {bill.supplier.name}",
        lines=[
            {"account": "1300", "debit": bill.subtotal, "credit": 0, "description": bill.number},
            {"account": "1400", "debit": bill.tax, "credit": 0, "description": "ضريبة مدخلات"},
            {"account": "2100", "debit": 0, "credit": bill.total, "description": bill.number},
        ],
        reference_type="supplier_bill",
        reference_id=bill.pk,
        reference_number=bill.number,
        user=user,
    )
    bill.journal_entry = entry
    bill.save(update_fields=["journal_entry"])
    audit(user, "إصدار فاتورة مورد", bill, f"فاتورة {bill.number} بمبلغ {bill.total}")
    return bill


def apply_bill_payment(bill_id, amount):
    bill = SupplierBill.objects.select_for_update().get(pk=bill_id)
    if bill.status == SupplierBill.STATUS_VOID:
        raise ValidationError("لا يمكن تسجيل دفعة على فاتورة مورد ملغاة.")
    bill.paid_amount = min(bill.paid_amount + _dec(amount), bill.total)
    if bill.paid_amount <= 0:
        bill.status = SupplierBill.STATUS_UNPAID
    elif bill.paid_amount < bill.total:
        bill.status = SupplierBill.STATUS_PARTIAL
    else:
        bill.status = SupplierBill.STATUS_PAID
    bill.save(update_fields=["paid_amount", "status"])
    return bill


@transaction.atomic
def cancel_purchase_order(order, user):
    if order.receipts.exists() or order.bills.exists():
        raise ValidationError("لا يمكن إلغاء أمر تم استلام أو فوترة كميات منه.")
    if order.status == PurchaseOrder.STATUS_CANCELLED:
        raise ValidationError("الأمر ملغى مسبقاً.")
    order.status = PurchaseOrder.STATUS_CANCELLED
    order.save(update_fields=["status"])
    audit(user, "إلغاء أمر شراء", order, f"إلغاء الأمر {order.number}")


@transaction.atomic
def generate_reorder_drafts(user):
    """ينشئ مسودات أوامر شراء من المخزون المنخفض مجمّعة حسب المورد (PUR-04)."""
    products = low_stock_products()
    groups = {}
    unassigned = []
    for product in products:
        link = SupplierProduct.objects.filter(product=product).select_related("supplier").first()
        if link is None:
            unassigned.append(product)
            continue
        groups.setdefault(link.supplier, []).append((product, link))
    created = []
    for supplier, items in groups.items():
        order = PurchaseOrder.objects.create(
            number=next_doc("purchase_order", "po_prefix"),
            supplier=supplier,
            date=timezone.localdate(),
            status=PurchaseOrder.STATUS_DRAFT,
            notes="مسودة مُولّدة من المخزون المنخفض",
            created_by=user,
        )
        for product, link in items:
            stock = product.stock_total
            quantity = max(product.reorder_level - stock, product.reorder_level)
            PurchaseOrderLine.objects.create(
                order=order,
                product=product,
                quantity=quantity,
                unit_price=link.price,
                tax_rate=CompanySettings.get().tax_rate,
            )
        recalculate_order(order)
        order.requires_approval = order.total >= CompanySettings.get().po_approval_threshold
        order.save(update_fields=["requires_approval"])
        created.append(order)
        audit(user, "إنشاء مسودة إعادة طلب", order, f"للمورد {supplier.name}")
    return created, unassigned
