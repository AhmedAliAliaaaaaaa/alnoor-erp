from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Sum


class Category(models.Model):
    name = models.CharField("اسم الفئة", max_length=100, unique=True)
    description = models.CharField("الوصف", max_length=255, blank=True)

    class Meta:
        verbose_name = "فئة منتج"
        verbose_name_plural = "فئات المنتجات"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Warehouse(models.Model):
    name = models.CharField("اسم المستودع", max_length=100, unique=True)
    code = models.CharField("الرمز", max_length=20, unique=True)
    location = models.CharField("الموقع", max_length=150, blank=True)
    is_active = models.BooleanField("نشط", default=True)

    class Meta:
        verbose_name = "مستودع"
        verbose_name_plural = "المستودعات"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    UNIT_CHOICES = [
        ("قطعة", "قطعة"),
        ("كرتون", "كرتون"),
        ("كجم", "كجم"),
        ("لتر", "لتر"),
        ("متر", "متر"),
        ("خدمة", "خدمة"),
    ]
    sku = models.CharField("رمز المنتج", max_length=40, unique=True)
    name = models.CharField("اسم المنتج", max_length=150)
    category = models.ForeignKey(
        Category, verbose_name="الفئة", on_delete=models.PROTECT, related_name="products"
    )
    unit = models.CharField("الوحدة", max_length=20, choices=UNIT_CHOICES, default="قطعة")
    cost_price = models.DecimalField(
        "سعر التكلفة", max_digits=14, decimal_places=2, default=Decimal("0.00")
    )
    sale_price = models.DecimalField(
        "سعر البيع", max_digits=14, decimal_places=2, default=Decimal("0.00")
    )
    reorder_level = models.DecimalField(
        "الحد الأدنى للمخزون", max_digits=14, decimal_places=2, default=Decimal("0.00")
    )
    is_active = models.BooleanField("نشط", default=True)
    is_service = models.BooleanField("خدمة (بدون مخزون)", default=False)
    description = models.TextField("الوصف", blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أنشأه",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_products",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "منتج"
        verbose_name_plural = "المنتجات"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.sku})"

    @property
    def stock_total(self):
        total = self.stock_levels.aggregate(total=Sum("quantity"))["total"]
        return total or Decimal("0")

    @property
    def stock_value(self):
        return self.stock_total * self.cost_price


class StockLevel(models.Model):
    product = models.ForeignKey(
        Product, verbose_name="المنتج", on_delete=models.CASCADE, related_name="stock_levels"
    )
    warehouse = models.ForeignKey(
        Warehouse, verbose_name="المستودع", on_delete=models.CASCADE, related_name="stock_levels"
    )
    quantity = models.DecimalField("الكمية", max_digits=16, decimal_places=2, default=Decimal("0.00"))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "رصيد مخزون"
        verbose_name_plural = "أرصدة المخزون"
        unique_together = ("product", "warehouse")
        ordering = ["product__name", "warehouse__name"]

    def __str__(self):
        return f"{self.product} - {self.warehouse}: {self.quantity}"

    @property
    def value(self):
        return self.quantity * self.product.cost_price


class StockMovement(models.Model):
    TYPE_RECEIPT = "receipt"
    TYPE_DELIVERY = "delivery"
    TYPE_TRANSFER = "transfer"
    TYPE_ADJUSTMENT = "adjustment"
    TYPE_CHOICES = [
        (TYPE_RECEIPT, "استلام"),
        (TYPE_DELIVERY, "تسليم"),
        (TYPE_TRANSFER, "تحويل"),
        (TYPE_ADJUSTMENT, "تسوية"),
    ]
    product = models.ForeignKey(Product, verbose_name="المنتج", on_delete=models.PROTECT, related_name="movements")
    warehouse = models.ForeignKey(Warehouse, verbose_name="المستودع", on_delete=models.PROTECT, related_name="movements")
    movement_type = models.CharField("نوع الحركة", max_length=20, choices=TYPE_CHOICES)
    direction = models.SmallIntegerField("الاتجاه", choices=[(1, "إضافة"), (-1, "خصم")], default=1)
    quantity = models.DecimalField("الكمية", max_digits=16, decimal_places=2)
    unit_cost = models.DecimalField("تكلفة الوحدة", max_digits=14, decimal_places=2, default=Decimal("0.00"))
    reason = models.CharField("السبب / البيان", max_length=255, blank=True)
    source_type = models.CharField("نوع المستند المصدر", max_length=40, blank=True)
    source_id = models.CharField("معرف المستند المصدر", max_length=40, blank=True)
    source_number = models.CharField("رقم المستند المصدر", max_length=40, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="المستخدم",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="stock_movements",
    )
    created_at = models.DateTimeField("التاريخ", auto_now_add=True)

    class Meta:
        verbose_name = "حركة مخزون"
        verbose_name_plural = "حركات المخزون"
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"{self.get_movement_type_display()} - {self.product} - {self.quantity}"

    @property
    def signed_quantity(self):
        return self.quantity * self.direction

    @property
    def total_cost(self):
        return self.quantity * self.unit_cost
