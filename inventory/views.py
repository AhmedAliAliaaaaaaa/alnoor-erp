from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render

from core.permissions import perm_required
from core.services import audit

from .forms import AdjustmentForm, CategoryForm, ProductForm, TransferForm, WarehouseForm
from .models import Category, Product, StockLevel, StockMovement, Warehouse
from .services import (
    adjust_stock,
    available_qty,
    low_stock_products,
    transfer_stock,
)


@perm_required("inventory", "view")
def product_list(request):
    qs = Product.objects.select_related("category").annotate(stock=Sum("stock_levels__quantity")).order_by("name")
    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "")
    status = request.GET.get("status", "")
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(sku__icontains=q))
    if category:
        qs = qs.filter(category_id=category)
    if status == "active":
        qs = qs.filter(is_active=True)
    elif status == "inactive":
        qs = qs.filter(is_active=False)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "inventory/product_list.html",
        {
            "page_obj": page,
            "q": q,
            "category": category,
            "status": status,
            "categories": Category.objects.all(),
        },
    )


@perm_required("inventory", "create")
def product_create(request):
    form = ProductForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        product = form.save(commit=False)
        product.created_by = request.user
        product.save()
        audit(request.user, "إنشاء منتج", product, f"إضافة المنتج {product.name}", request)
        messages.success(request, "تم إضافة المنتج بنجاح.")
        return redirect("inventory:product_list")
    return render(request, "inventory/product_form.html", {"form": form, "title": "إضافة منتج"})


@perm_required("inventory", "edit")
def product_edit(request, pk):
    product = get_object_or_404(Product, pk=pk)
    form = ProductForm(request.POST or None, instance=product)
    if request.method == "POST" and form.is_valid():
        product = form.save()
        audit(request.user, "تعديل منتج", product, f"تعديل المنتج {product.name}", request)
        messages.success(request, "تم تحديث المنتج.")
        return redirect("inventory:product_list")
    return render(
        request,
        "inventory/product_form.html",
        {"form": form, "title": f"تعديل: {product.name}", "object": product},
    )


@perm_required("inventory", "view")
def product_card(request, pk):
    product = get_object_or_404(Product, pk=pk)
    movements = product.movements.select_related("warehouse", "created_by")[:100]
    levels = product.stock_levels.select_related("warehouse")
    return render(
        request,
        "inventory/product_card.html",
        {
            "product": product,
            "movements": movements,
            "levels": levels,
            "available": available_qty(product),
        },
    )


@perm_required("inventory", "view")
def category_list(request):
    form = CategoryForm(request.POST or None)
    if request.method == "POST":
        if not request.user.can("inventory", "create"):
            messages.error(request, "لا تملك صلاحية إضافة فئة.")
            return redirect("inventory:category_list")
        if form.is_valid():
            category = form.save()
            audit(request.user, "إنشاء فئة", category, request=request)
            messages.success(request, "تم إضافة الفئة.")
            return redirect("inventory:category_list")
    categories = Category.objects.annotate(products_count=Count("products"))
    return render(request, "inventory/category_list.html", {"form": form, "categories": categories})


@perm_required("inventory", "edit")
def category_edit(request, pk):
    category = get_object_or_404(Category, pk=pk)
    form = CategoryForm(request.POST or None, instance=category)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "تم تحديث الفئة.")
        return redirect("inventory:category_list")
    return render(
        request,
        "inventory/category_form.html",
        {"form": form, "title": f"تعديل الفئة: {category.name}"},
    )


@perm_required("inventory", "view")
def warehouse_list(request):
    form = WarehouseForm(request.POST or None)
    if request.method == "POST":
        if not request.user.can("inventory", "create"):
            messages.error(request, "لا تملك صلاحية إضافة مستودع.")
            return redirect("inventory:warehouse_list")
        if form.is_valid():
            warehouse = form.save()
            audit(request.user, "إنشاء مستودع", warehouse, request=request)
            messages.success(request, "تم إضافة المستودع.")
            return redirect("inventory:warehouse_list")
    warehouses = Warehouse.objects.all()
    return render(
        request, "inventory/warehouse_list.html", {"form": form, "warehouses": warehouses}
    )


@perm_required("inventory", "edit")
def warehouse_edit(request, pk):
    warehouse = get_object_or_404(Warehouse, pk=pk)
    form = WarehouseForm(request.POST or None, instance=warehouse)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "تم تحديث المستودع.")
        return redirect("inventory:warehouse_list")
    return render(
        request,
        "inventory/warehouse_form.html",
        {"form": form, "title": f"تعديل المستودع: {warehouse.name}"},
    )


@perm_required("inventory", "view")
def stock_levels(request):
    qs = StockLevel.objects.select_related("product", "warehouse").filter(quantity__gt=0)
    q = request.GET.get("q", "").strip()
    warehouse = request.GET.get("warehouse", "")
    if q:
        qs = qs.filter(Q(product__name__icontains=q) | Q(product__sku__icontains=q))
    if warehouse:
        qs = qs.filter(warehouse_id=warehouse)
    total_value = sum((level.quantity * level.product.cost_price for level in qs), Decimal("0"))
    page = Paginator(qs, 30).get_page(request.GET.get("page"))
    return render(
        request,
        "inventory/stock_levels.html",
        {
            "page_obj": page,
            "q": q,
            "warehouse": warehouse,
            "warehouses": Warehouse.objects.all(),
            "total_value": total_value,
        },
    )


@perm_required("inventory", "view")
def low_stock(request):
    products = low_stock_products()
    for product in products:
        product.shortage = product.reorder_level - (product.stock or 0)
    return render(request, "inventory/low_stock.html", {"products": products})


@perm_required("inventory", "view")
def valuation(request):
    levels = StockLevel.objects.select_related("product", "warehouse").filter(quantity__gt=0)
    warehouse = request.GET.get("warehouse", "")
    if warehouse:
        levels = levels.filter(warehouse_id=warehouse)
    rows = [
        {"level": level, "value": level.quantity * level.product.cost_price} for level in levels
    ]
    total = sum((row["value"] for row in rows), Decimal("0"))
    by_warehouse = {}
    for row in rows:
        wh = row["level"].warehouse.name
        by_warehouse[wh] = by_warehouse.get(wh, Decimal("0")) + row["value"]
    return render(
        request,
        "inventory/valuation.html",
        {
            "rows": rows,
            "total": total,
            "by_warehouse": by_warehouse,
            "warehouses": Warehouse.objects.all(),
            "warehouse": warehouse,
        },
    )


@perm_required("inventory", "view")
def movement_list(request):
    qs = StockMovement.objects.select_related("product", "warehouse", "created_by")
    movement_type = request.GET.get("type", "")
    warehouse = request.GET.get("warehouse", "")
    q = request.GET.get("q", "").strip()
    if movement_type:
        qs = qs.filter(movement_type=movement_type)
    if warehouse:
        qs = qs.filter(warehouse_id=warehouse)
    if q:
        qs = qs.filter(Q(product__name__icontains=q) | Q(source_number__icontains=q) | Q(reason__icontains=q))
    page = Paginator(qs, 40).get_page(request.GET.get("page"))
    return render(
        request,
        "inventory/movement_list.html",
        {
            "page_obj": page,
            "types": StockMovement.TYPE_CHOICES,
            "warehouses": Warehouse.objects.all(),
            "movement_type": movement_type,
            "warehouse": warehouse,
            "q": q,
        },
    )


@perm_required("inventory", "create")
def transfer_create(request):
    form = TransferForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            transfer_stock(
                product=form.cleaned_data["product"],
                from_warehouse=form.cleaned_data["from_warehouse"],
                to_warehouse=form.cleaned_data["to_warehouse"],
                quantity=form.cleaned_data["quantity"],
                reason=form.cleaned_data.get("reason", ""),
                user=request.user,
            )
            audit(request.user, "تحويل مخزون", details=form.cleaned_data["product"].name, request=request)
            messages.success(request, "تم تنفيذ التحويل بين المستودعين.")
            return redirect("inventory:movement_list")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return render(
        request,
        "inventory/movement_form.html",
        {"form": form, "title": "تحويل بين المستودعات", "subtitle": "التحويل لا يغيّر إجمالي المخزون."},
    )


@perm_required("inventory", "approve")
def adjustment_create(request):
    form = AdjustmentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            adjust_stock(
                product=form.cleaned_data["product"],
                warehouse=form.cleaned_data["warehouse"],
                direction=int(form.cleaned_data["direction"]),
                quantity=form.cleaned_data["quantity"],
                reason=form.cleaned_data["reason"],
                user=request.user,
            )
            audit(request.user, "تسوية مخزون", details=form.cleaned_data["reason"], request=request)
            messages.success(request, "تم تسجيل التسوية وترحيل فرق القيمة إلى المحاسبة.")
            return redirect("inventory:movement_list")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return render(
        request,
        "inventory/movement_form.html",
        {
            "form": form,
            "title": "تسوية مخزون",
            "subtitle": "تُستخدم بعد الجرد أو التلف، وتُرحّل قيمة الفرق إلى المحاسبة.",
        },
    )
