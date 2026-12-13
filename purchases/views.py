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
from inventory.services import low_stock_products

from .forms import PurchaseOrderForm, ReceiptForm, SupplierForm, SupplierProductForm
from .models import PurchaseOrder, Supplier, SupplierBill, SupplierProduct
from .services import (
    approve_purchase_order,
    cancel_purchase_order,
    create_purchase_order,
    create_supplier_bill,
    generate_reorder_drafts,
    receive_goods,
    submit_purchase_order,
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
            raise ValidationError("قيم البنود غير صحيحة.")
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


@perm_required("purchases", "view")
def supplier_list(request):
    qs = Supplier.objects.all()
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(phone__icontains=q) | Q(email__icontains=q))
    if status == "active":
        qs = qs.filter(is_active=True)
    elif status == "inactive":
        qs = qs.filter(is_active=False)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(request, "purchases/supplier_list.html", {"page_obj": page, "q": q, "status": status})


@perm_required("purchases", "create")
def supplier_create(request):
    form = SupplierForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        supplier = form.save()
        audit(request.user, "إنشاء مورد", supplier, f"إضافة المورد {supplier.name}", request)
        messages.success(request, "تم إضافة المورد.")
        return redirect("purchases:supplier_list")
    return render(request, "purchases/supplier_form.html", {"form": form, "title": "إضافة مورد"})


@perm_required("purchases", "edit")
def supplier_edit(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    form = SupplierForm(request.POST or None, instance=supplier)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "تم تحديث المورد.")
        return redirect("purchases:supplier_detail", pk=supplier.pk)
    return render(
        request,
        "purchases/supplier_form.html",
        {"form": form, "title": f"تعديل: {supplier.name}", "object": supplier},
    )


@perm_required("purchases", "view")
def supplier_detail(request, pk):
    supplier = get_object_or_404(Supplier, pk=pk)
    products = supplier.products.select_related("product")
    form = SupplierProductForm(request.POST or None)
    if request.method == "POST":
        if not request.user.can("purchases", "edit"):
            messages.error(request, "لا تملك صلاحية تعديل أسعار التوريد.")
            return redirect("purchases:supplier_detail", pk=supplier.pk)
        if form.is_valid():
            SupplierProduct.objects.update_or_create(
                supplier=supplier,
                product=form.cleaned_data["product"],
                defaults={
                    "price": form.cleaned_data["price"],
                    "lead_time_days": form.cleaned_data["lead_time_days"],
                },
            )
            messages.success(request, "تم حفظ منتج المورد وسعر التوريد.")
            return redirect("purchases:supplier_detail", pk=supplier.pk)
    return render(
        request,
        "purchases/supplier_detail.html",
        {
            "supplier": supplier,
            "products": products,
            "form": form,
            "orders": supplier.orders.all()[:10],
            "bills": supplier.bills.all()[:10],
        },
    )


@perm_required("purchases", "view")
def po_list(request):
    qs = PurchaseOrder.objects.select_related("supplier")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(supplier__name__icontains=q))
    if status:
        qs = qs.filter(status=status)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "purchases/po_list.html",
        {
            "page_obj": page,
            "q": q,
            "status": status,
            "statuses": PurchaseOrder.STATUS_CHOICES,
        },
    )


@perm_required("purchases", "create")
def po_create(request):
    form = PurchaseOrderForm(request.POST or None, initial={"date": timezone.localdate()})
    products = Product.objects.filter(is_active=True)
    if request.method == "POST" and form.is_valid():
        try:
            lines = _parse_line_items(request)
            order = create_purchase_order(
                supplier=form.cleaned_data["supplier"],
                date=form.cleaned_data["date"],
                notes=form.cleaned_data.get("notes", ""),
                lines=lines,
                user=request.user,
            )
            if order.requires_approval:
                messages.warning(
                    request,
                    f"تم إنشاء الأمر {order.number}. قيمته تتجاوز حد الاعتماد، أرسله للاعتماد المدير.",
                )
            else:
                messages.success(request, f"تم إنشاء أمر الشراء {order.number}.")
            return redirect("purchases:po_detail", pk=order.pk)
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return render(
        request,
        "purchases/po_form.html",
        {"form": form, "products": products, "default_tax": CompanySettings.get().tax_rate},
    )


@perm_required("purchases", "view")
def po_detail(request, pk):
    order = get_object_or_404(PurchaseOrder.objects.select_related("supplier"), pk=pk)
    can_bill = any(line.remaining_bill > 0 for line in order.lines.all())
    return render(
        request,
        "purchases/po_detail.html",
        {"order": order, "can_bill": can_bill, "warehouses": Warehouse.objects.filter(is_active=True)},
    )


@perm_required("purchases", "edit")
def po_submit(request, pk):
    order = get_object_or_404(PurchaseOrder, pk=pk)
    if request.method == "POST":
        try:
            submit_purchase_order(order, request.user)
            if order.status == PurchaseOrder.STATUS_PENDING:
                messages.info(request, "تم إرسال الأمر إلى انتظار الاعتماد.")
            else:
                messages.success(request, "تم اعتماد الأمر تلقائياً لأنه دون حد الاعتماد.")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("purchases:po_detail", pk=order.pk)


@perm_required("purchases", "approve")
def po_approve(request, pk):
    order = get_object_or_404(PurchaseOrder, pk=pk)
    if request.method == "POST":
        try:
            approve_purchase_order(order, request.user)
            messages.success(request, "تم اعتماد أمر الشراء.")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("purchases:po_detail", pk=order.pk)


@perm_required("purchases", "approve")
def po_cancel(request, pk):
    order = get_object_or_404(PurchaseOrder, pk=pk)
    if request.method == "POST":
        try:
            cancel_purchase_order(order, request.user)
            messages.info(request, "تم إلغاء أمر الشراء.")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("purchases:po_detail", pk=order.pk)


@any_perm_required(("purchases", "edit"), ("inventory", "edit"))
def po_receive(request, pk):
    order = get_object_or_404(PurchaseOrder.objects.select_related("supplier"), pk=pk)
    lines = list(order.lines.select_related("product"))
    if request.method == "POST":
        form = ReceiptForm(request.POST)
        if form.is_valid():
            quantities = {line.pk: request.POST.get(f"qty_{line.pk}", "0") for line in lines}
            try:
                receipt = receive_goods(
                    order=order,
                    warehouse=form.cleaned_data["warehouse"],
                    quantities=quantities,
                    user=request.user,
                    date=form.cleaned_data["date"],
                    notes=form.cleaned_data.get("notes", ""),
                )
                messages.success(request, f"تم إنشاء محضر الاستلام {receipt.number} وإضافة المخزون.")
                return redirect("purchases:po_detail", pk=order.pk)
            except ValidationError as exc:
                messages.error(request, "؛ ".join(exc.messages))
        else:
            messages.error(request, "تحقق من بيانات الاستلام.")
    else:
        form = ReceiptForm(initial={"date": timezone.localdate()})
    return render(
        request,
        "purchases/receipt_form.html",
        {"order": order, "lines": lines, "form": form},
    )


@perm_required("purchases", "create")
def po_bill(request, pk):
    order = get_object_or_404(PurchaseOrder, pk=pk)
    if request.method == "POST":
        try:
            bill = create_supplier_bill(order, request.user)
            messages.success(request, f"تم إنشاء فاتورة المورد {bill.number} وترحيل المستحق.")
            return redirect("purchases:bill_detail", pk=bill.pk)
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("purchases:po_detail", pk=order.pk)


@any_perm_required(("purchases", "view"), ("accounting", "view"))
def bill_list(request):
    qs = SupplierBill.objects.select_related("supplier")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    overdue = request.GET.get("overdue", "")
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(supplier__name__icontains=q))
    if status:
        qs = qs.filter(status=status)
    if overdue == "1":
        qs = qs.filter(
            status__in=[SupplierBill.STATUS_UNPAID, SupplierBill.STATUS_PARTIAL],
            due_date__lt=timezone.localdate(),
        )
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "purchases/bill_list.html",
        {
            "page_obj": page,
            "q": q,
            "status": status,
            "statuses": SupplierBill.STATUS_CHOICES,
            "overdue": overdue,
        },
    )


@any_perm_required(("purchases", "view"), ("accounting", "view"))
def bill_detail(request, pk):
    bill = get_object_or_404(SupplierBill.objects.select_related("supplier", "order"), pk=pk)
    allocations = PaymentAllocation.objects.filter(
        document_type=PaymentAllocation.DOC_BILL, document_id=bill.pk
    ).select_related("payment")
    return render(
        request,
        "purchases/bill_detail.html",
        {"bill": bill, "allocations": allocations},
    )


@perm_required("purchases", "view")
def reorder(request):
    products = low_stock_products()
    rows = []
    for product in products:
        link = SupplierProduct.objects.filter(product=product).select_related("supplier").first()
        product.shortage = product.reorder_level - (product.stock or 0)
        rows.append({"product": product, "link": link})
    if request.method == "POST":
        if not request.user.can("purchases", "create"):
            messages.error(request, "لا تملك صلاحية إنشاء أوامر الشراء.")
            return redirect("purchases:reorder")
        created, unassigned = generate_reorder_drafts(request.user)
        if created:
            messages.success(
                request,
                f"تم إنشاء {len(created)} مسودة أمر شراء مجمّعة حسب المورد: "
                + "، ".join(order.number for order in created),
            )
        if unassigned:
            messages.warning(
                request,
                "منتجات دون مورد مرتبط ولم تُضف: " + "، ".join(product.name for product in unassigned),
            )
        if not created and not unassigned:
            messages.info(request, "لا توجد منتجات تحت الحد الأدنى حالياً.")
        return redirect("purchases:po_list")
    return render(request, "purchases/reorder.html", {"rows": rows})
