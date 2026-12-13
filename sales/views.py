from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounting.models import PaymentAllocation
from core.models import CompanySettings
from core.permissions import any_perm_required, perm_required
from core.services import audit
from inventory.models import Product, Warehouse
from inventory.services import available_qty

from .forms import CustomerForm, DeliveryForm, QuoteForm
from .models import Customer, Invoice, Quote, SalesOrder
from .services import (
    cancel_order,
    confirm_order,
    convert_quote_to_order,
    create_quote,
    credit_warning,
    customer_statement,
    deliver_order,
    invoice_order,
)


def _parse_line_items(request):
    product_ids = request.POST.getlist("product_id")
    quantities = request.POST.getlist("quantity")
    prices = request.POST.getlist("unit_price")
    discounts = request.POST.getlist("discount")
    tax_rates = request.POST.getlist("tax_rate")
    descriptions = request.POST.getlist("description")
    default_tax = CompanySettings.get().tax_rate
    items = []
    for index, product_id in enumerate(product_ids):
        if not product_id:
            continue
        product = Product.objects.filter(pk=product_id, is_active=True).first()
        if product is None:
            raise ValidationError("منتج غير صالح في أحد البنود.")
        try:
            quantity = Decimal(quantities[index] or "0")
            price = Decimal(prices[index] or "0")
            discount = Decimal(discounts[index] or "0")
            tax_rate = Decimal(tax_rates[index] or default_tax)
        except (InvalidOperation, IndexError):
            raise ValidationError("قيم البنود غير صحيحة. تحقق من الكميات والأسعار.")
        if quantity <= 0:
            raise ValidationError(f"كمية المنتج {product.name} يجب أن تكون أكبر من صفر.")
        if price < 0 or discount < 0 or discount > quantity * price:
            raise ValidationError(f"سعر أو خصم المنتج {product.name} غير صحيح.")
        items.append(
            {
                "product": product,
                "quantity": quantity,
                "unit_price": price,
                "discount": discount,
                "tax_rate": tax_rate,
                "description": (descriptions[index] if index < len(descriptions) else "") or "",
            }
        )
    if not items:
        raise ValidationError("أضف بنداً واحداً على الأقل.")
    return items


@perm_required("sales", "view")
def customer_list(request):
    qs = Customer.objects.all()
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    if q:
        qs = qs.filter(
            Q(name__icontains=q) | Q(phone__icontains=q) | Q(email__icontains=q) | Q(contact_person__icontains=q)
        )
    if status == "active":
        qs = qs.filter(is_active=True)
    elif status == "inactive":
        qs = qs.filter(is_active=False)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(request, "sales/customer_list.html", {"page_obj": page, "q": q, "status": status})


@perm_required("sales", "create")
def customer_create(request):
    form = CustomerForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        customer = form.save()
        audit(request.user, "إنشاء عميل", customer, f"إضافة العميل {customer.name}", request)
        messages.success(request, "تم إضافة العميل.")
        return redirect("sales:customer_list")
    return render(request, "sales/customer_form.html", {"form": form, "title": "إضافة عميل"})


@perm_required("sales", "edit")
def customer_edit(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    form = CustomerForm(request.POST or None, instance=customer)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit(request.user, "تعديل عميل", customer, request=request)
        messages.success(request, "تم تحديث العميل.")
        return redirect("sales:customer_detail", pk=customer.pk)
    return render(
        request,
        "sales/customer_form.html",
        {"form": form, "title": f"تعديل: {customer.name}", "object": customer},
    )


@perm_required("sales", "view")
def customer_detail(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    entries, balance = customer_statement(customer)
    invoices = customer.invoices.exclude(status=Invoice.STATUS_VOID).order_by("-date")[:20]
    return render(
        request,
        "sales/customer_detail.html",
        {
            "customer": customer,
            "entries": entries,
            "balance": balance,
            "invoices": invoices,
        },
    )


@perm_required("sales", "view")
def quote_list(request):
    qs = Quote.objects.select_related("customer")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(customer__name__icontains=q))
    if status:
        qs = qs.filter(status=status)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "sales/quote_list.html",
        {"page_obj": page, "q": q, "status": status, "statuses": Quote.STATUS_CHOICES},
    )


@perm_required("sales", "create")
def quote_create(request):
    initial = {"date": timezone.localdate()}
    form = QuoteForm(request.POST or None, initial=initial)
    products = Product.objects.filter(is_active=True).select_related("category")
    if request.method == "POST" and form.is_valid():
        try:
            lines = _parse_line_items(request)
            quote = create_quote(
                customer=form.cleaned_data["customer"],
                date=form.cleaned_data["date"],
                valid_until=form.cleaned_data.get("valid_until"),
                notes=form.cleaned_data.get("notes", ""),
                lines=lines,
                user=request.user,
            )
            warning = credit_warning(quote.customer, quote.total)
            if warning:
                messages.warning(request, warning)
            messages.success(request, f"تم إنشاء عرض السعر {quote.number}.")
            return redirect("sales:quote_detail", pk=quote.pk)
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return render(
        request,
        "sales/quote_form.html",
        {"form": form, "products": products, "default_tax": CompanySettings.get().tax_rate},
    )


@perm_required("sales", "view")
def quote_detail(request, pk):
    quote = get_object_or_404(Quote.objects.select_related("customer"), pk=pk)
    return render(request, "sales/quote_detail.html", {"quote": quote})


@perm_required("sales", "edit")
def quote_send(request, pk):
    quote = get_object_or_404(Quote, pk=pk)
    if request.method == "POST":
        quote.status = Quote.STATUS_SENT
        quote.save(update_fields=["status"])
        audit(request.user, "إرسال عرض سعر", quote, request=request)
        messages.success(request, "تم تحويل العرض إلى «مرسل».")
    return redirect("sales:quote_detail", pk=quote.pk)


@perm_required("sales", "edit")
def quote_reject(request, pk):
    quote = get_object_or_404(Quote, pk=pk)
    if request.method == "POST":
        quote.status = Quote.STATUS_REJECTED
        quote.save(update_fields=["status"])
        audit(request.user, "رفض عرض سعر", quote, request=request)
        messages.info(request, "تم رفض عرض السعر.")
    return redirect("sales:quote_detail", pk=quote.pk)


@perm_required("sales", "edit")
def quote_convert(request, pk):
    quote = get_object_or_404(Quote, pk=pk)
    if request.method == "POST":
        try:
            order = convert_quote_to_order(quote, request.user)
            messages.success(request, f"تم تحويل العرض إلى أمر البيع {order.number}. راجع الأمر ثم أكّده.")
            return redirect("sales:order_detail", pk=order.pk)
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("sales:quote_detail", pk=quote.pk)


@perm_required("sales", "view")
def quote_print(request, pk):
    quote = get_object_or_404(Quote.objects.select_related("customer"), pk=pk)
    return render(request, "sales/quote_print.html", {"quote": quote})


@perm_required("sales", "view")
def order_list(request):
    qs = SalesOrder.objects.select_related("customer")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(customer__name__icontains=q))
    if status:
        qs = qs.filter(status=status)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "sales/order_list.html",
        {"page_obj": page, "q": q, "status": status, "statuses": SalesOrder.STATUS_CHOICES},
    )


@perm_required("sales", "view")
def order_detail(request, pk):
    order = get_object_or_404(SalesOrder.objects.select_related("customer"), pk=pk)
    rows = [
        {"line": line, "available": available_qty(line.product)}
        for line in order.lines.select_related("product")
    ]
    warning = credit_warning(order.customer, order.total) if order.status == SalesOrder.STATUS_DRAFT else None
    can_invoice = any(line.remaining_invoice > 0 for line in order.lines.all())
    return render(
        request,
        "sales/order_detail.html",
        {
            "order": order,
            "rows": rows,
            "credit_warning": warning,
            "can_invoice": can_invoice,
            "warehouses": Warehouse.objects.filter(is_active=True),
        },
    )


@perm_required("sales", "edit")
def order_confirm(request, pk):
    order = get_object_or_404(SalesOrder, pk=pk)
    if request.method == "POST":
        allow_shortage = request.POST.get("allow_shortage") == "1"
        try:
            shortages = confirm_order(order, request.user, allow_shortage=allow_shortage)
            if shortages:
                messages.warning(request, "تم التأكيد مع طلب مؤجل لنقص المخزون في بعض البنود.")
            else:
                messages.success(request, "تم تأكيد أمر البيع.")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("sales:order_detail", pk=order.pk)


@perm_required("sales", "approve")
def order_cancel(request, pk):
    order = get_object_or_404(SalesOrder, pk=pk)
    if request.method == "POST":
        try:
            cancel_order(order, request.user)
            messages.info(request, "تم إلغاء أمر البيع.")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("sales:order_detail", pk=order.pk)


@any_perm_required(("sales", "edit"), ("inventory", "edit"))
def order_deliver(request, pk):
    order = get_object_or_404(SalesOrder.objects.select_related("customer"), pk=pk)
    lines = list(order.lines.select_related("product"))
    if request.method == "POST":
        form = DeliveryForm(request.POST)
        if form.is_valid():
            quantities = {}
            for line in lines:
                quantities[line.pk] = request.POST.get(f"qty_{line.pk}", "0")
            try:
                delivery = deliver_order(
                    order=order,
                    warehouse=form.cleaned_data["warehouse"],
                    quantities=quantities,
                    user=request.user,
                    date=form.cleaned_data["date"],
                    notes=form.cleaned_data.get("notes", ""),
                )
                messages.success(request, f"تم إنشاء مذكرة التسليم {delivery.number} وخصم المخزون.")
                return redirect("sales:order_detail", pk=order.pk)
            except ValidationError as exc:
                messages.error(request, "؛ ".join(exc.messages))
        else:
            messages.error(request, "تحقق من بيانات التسليم.")
    else:
        form = DeliveryForm(initial={"date": timezone.localdate()})
    return render(
        request,
        "sales/delivery_form.html",
        {"order": order, "lines": lines, "form": form},
    )


@perm_required("sales", "create")
def order_invoice(request, pk):
    order = get_object_or_404(SalesOrder, pk=pk)
    if request.method == "POST":
        try:
            invoice = invoice_order(order, request.user)
            messages.success(request, f"تم إصدار الفاتورة {invoice.number} وترحيل القيد المحاسبي.")
            return redirect("sales:invoice_detail", pk=invoice.pk)
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("sales:order_detail", pk=order.pk)


@any_perm_required(("sales", "view"), ("accounting", "view"))
def invoice_list(request):
    qs = Invoice.objects.select_related("customer")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    overdue = request.GET.get("overdue", "")
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(customer__name__icontains=q))
    if status:
        qs = qs.filter(status=status)
    today = timezone.localdate()
    if overdue == "1":
        qs = qs.filter(
            status__in=[Invoice.STATUS_UNPAID, Invoice.STATUS_PARTIAL], due_date__lt=today
        )
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "sales/invoice_list.html",
        {"page_obj": page, "q": q, "status": status, "statuses": Invoice.STATUS_CHOICES, "overdue": overdue},
    )


@any_perm_required(("sales", "view"), ("accounting", "view"))
def invoice_detail(request, pk):
    invoice = get_object_or_404(Invoice.objects.select_related("customer", "order"), pk=pk)
    allocations = PaymentAllocation.objects.filter(
        document_type=PaymentAllocation.DOC_INVOICE, document_id=invoice.pk
    ).select_related("payment")
    return render(
        request,
        "sales/invoice_detail.html",
        {"invoice": invoice, "allocations": allocations},
    )


@any_perm_required(("sales", "view"), ("accounting", "view"))
def invoice_print(request, pk):
    invoice = get_object_or_404(Invoice.objects.select_related("customer"), pk=pk)
    return render(request, "sales/invoice_print.html", {"invoice": invoice})
