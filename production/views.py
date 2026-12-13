from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.permissions import perm_required
from inventory.models import Product

from .forms import BOMForm, ProductionOrderForm
from .models import BillOfMaterials, ProductionOrder
from .services import (
    cancel_production,
    complete_production,
    create_bom,
    create_production_order,
    shortage_rows,
    start_production,
)


def _parse_bom_lines(request):
    component_ids = request.POST.getlist("component_id")
    quantities = request.POST.getlist("quantity")
    lines = []
    for index, component_id in enumerate(component_ids):
        if not component_id:
            continue
        component = Product.objects.filter(pk=component_id, is_active=True).first()
        if component is None:
            raise ValidationError("مكوّن غير صالح في أحد البنود.")
        try:
            quantity = Decimal(quantities[index] or "0")
        except (InvalidOperation, IndexError):
            raise ValidationError("كمية المكوّن غير صحيحة.")
        lines.append({"component": component, "quantity": quantity})
    if not lines:
        raise ValidationError("أضف مكوّناً واحداً على الأقل.")
    return lines


@perm_required("production", "view")
def order_list(request):
    qs = ProductionOrder.objects.select_related("product", "bom")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(product__name__icontains=q))
    if status:
        qs = qs.filter(status=status)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "production/order_list.html",
        {"page_obj": page, "q": q, "status": status, "statuses": ProductionOrder.STATUS_CHOICES},
    )


@perm_required("production", "create")
def order_create(request):
    form = ProductionOrderForm(request.POST or None, initial={"start_date": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        try:
            order = create_production_order(
                product=form.cleaned_data["product"],
                quantity=form.cleaned_data["quantity"],
                raw_warehouse=form.cleaned_data["raw_warehouse"],
                finished_warehouse=form.cleaned_data["finished_warehouse"],
                start_date=form.cleaned_data["start_date"],
                due_date=form.cleaned_data.get("due_date"),
                notes=form.cleaned_data.get("notes", ""),
                user=request.user,
            )
            if order.bom is None:
                messages.warning(
                    request,
                    f"تم إنشاء الأمر {order.number}، لكن لا توجد قائمة مواد لهذا المنتج — أضف قائمة مواد قبل البدء.",
                )
            else:
                messages.success(request, f"تم إنشاء أمر الإنتاج {order.number}.")
            return redirect("production:order_detail", pk=order.pk)
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return render(request, "production/order_form.html", {"form": form})


@perm_required("production", "view")
def order_detail(request, pk):
    order = get_object_or_404(ProductionOrder.objects.select_related("product", "bom"), pk=pk)
    rows = shortage_rows(order)
    return render(request, "production/order_detail.html", {"order": order, "rows": rows})


@perm_required("production", "edit")
def order_start(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method == "POST":
        try:
            start_production(order, request.user)
            messages.success(request, "تم بدء تنفيذ أمر الإنتاج.")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("production:order_detail", pk=order.pk)


@perm_required("production", "approve")
def order_complete(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method == "POST":
        try:
            complete_production(order, request.user)
            messages.success(
                request,
                f"تم إكمال الإنتاج وترحيل تكلفة {order.total_cost} إلى المخزون والمحاسبة.",
            )
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("production:order_detail", pk=order.pk)


@perm_required("production", "approve")
def order_cancel(request, pk):
    order = get_object_or_404(ProductionOrder, pk=pk)
    if request.method == "POST":
        try:
            cancel_production(order, request.user)
            messages.info(request, "تم إلغاء أمر الإنتاج.")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("production:order_detail", pk=order.pk)


@perm_required("production", "view")
def bom_list(request):
    boms = BillOfMaterials.objects.select_related("product").prefetch_related("lines__component")
    return render(request, "production/bom_list.html", {"boms": boms})


@perm_required("production", "create")
def bom_create(request):
    form = BOMForm(request.POST or None)
    products = Product.objects.filter(is_active=True, is_service=False)
    if request.method == "POST" and form.is_valid():
        try:
            lines = _parse_bom_lines(request)
            bom = create_bom(
                product=form.cleaned_data["product"],
                labor_cost_per_unit=form.cleaned_data["labor_cost_per_unit"],
                overhead_cost_per_unit=form.cleaned_data["overhead_cost_per_unit"],
                notes=form.cleaned_data.get("notes", ""),
                lines=lines,
                user=request.user,
            )
            messages.success(request, f"تم إنشاء قائمة مواد للمنتج {bom.product.name}.")
            return redirect("production:bom_list")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return render(request, "production/bom_form.html", {"form": form, "products": products})
