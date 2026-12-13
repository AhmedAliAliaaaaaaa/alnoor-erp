from decimal import Decimal

from django.conf import settings
from django.db import models


class BillOfMaterials(models.Model):
    product = models.OneToOneField(
        "inventory.Product",
        verbose_name="المنتج النهائي",
        on_delete=models.CASCADE,
        related_name="bom",
    )
    labor_cost_per_unit = models.DecimalField("تكلفة العمل للوحدة", max_digits=14, decimal_places=2, default=0)
    overhead_cost_per_unit = models.DecimalField("تكاليف غير مباشرة للوحدة", max_digits=14, decimal_places=2, default=0)
    notes = models.CharField("ملاحظات", max_length=255, blank=True)
    is_active = models.BooleanField("نشط", default=True)

    class Meta:
        verbose_name = "قائمة مواد"
        verbose_name_plural = "قوائم المواد"
        ordering = ["product__name"]

    def __str__(self):
        return f"BOM - {self.product.name}"

    @property
    def material_cost_per_unit(self):
        return sum((line.quantity * line.component.cost_price for line in self.lines.all()), Decimal("0"))

    @property
    def total_cost_per_unit(self):
        return self.material_cost_per_unit + self.labor_cost_per_unit + self.overhead_cost_per_unit


class BillOfMaterialsLine(models.Model):
    bom = models.ForeignKey(BillOfMaterials, on_delete=models.CASCADE, related_name="lines")
    component = models.ForeignKey(
        "inventory.Product", verbose_name="المكوّن", on_delete=models.PROTECT, related_name="bom_lines"
    )
    quantity = models.DecimalField("الكمية لكل وحدة", max_digits=14, decimal_places=4)

    class Meta:
        verbose_name = "مكوّن قائمة مواد"
        verbose_name_plural = "مكوّنات قوائم المواد"
        unique_together = ("bom", "component")

    def __str__(self):
        return f"{self.bom.product.name} - {self.component.name}"


class ProductionOrder(models.Model):
    STATUS_PLANNED = "planned"
    STATUS_IN_PROGRESS = "in_progress"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_PLANNED, "مخطط"),
        (STATUS_IN_PROGRESS, "قيد التنفيذ"),
        (STATUS_COMPLETED, "مكتمل"),
        (STATUS_CANCELLED, "ملغى"),
    ]
    number = models.CharField("رقم الأمر", max_length=30, unique=True)
    product = models.ForeignKey(
        "inventory.Product", verbose_name="المنتج النهائي", on_delete=models.PROTECT, related_name="production_orders"
    )
    bom = models.ForeignKey(
        BillOfMaterials,
        verbose_name="قائمة المواد",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
    )
    quantity = models.DecimalField("الكمية المطلوبة", max_digits=14, decimal_places=2)
    status = models.CharField("الحالة", max_length=20, choices=STATUS_CHOICES, default=STATUS_PLANNED)
    raw_warehouse = models.ForeignKey(
        "inventory.Warehouse",
        verbose_name="مستودع المواد",
        on_delete=models.PROTECT,
        related_name="production_raw_orders",
    )
    finished_warehouse = models.ForeignKey(
        "inventory.Warehouse",
        verbose_name="مستودع المنتج النهائي",
        on_delete=models.PROTECT,
        related_name="production_finished_orders",
    )
    start_date = models.DateField("تاريخ البدء")
    due_date = models.DateField("تاريخ الاستحقاق", null=True, blank=True)
    completed_at = models.DateTimeField("تاريخ الإكمال", null=True, blank=True)
    material_cost = models.DecimalField("تكلفة المواد", max_digits=16, decimal_places=2, default=0)
    labor_cost = models.DecimalField("تكلفة العمل", max_digits=16, decimal_places=2, default=0)
    overhead_cost = models.DecimalField("تكاليف غير مباشرة", max_digits=16, decimal_places=2, default=0)
    total_cost = models.DecimalField("إجمالي التكلفة", max_digits=16, decimal_places=2, default=0)
    unit_cost = models.DecimalField("تكلفة الوحدة", max_digits=16, decimal_places=2, default=0)
    notes = models.CharField("ملاحظات", max_length=255, blank=True)
    journal_entry = models.ForeignKey(
        "accounting.JournalEntry",
        verbose_name="قيد الإنتاج",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="production_orders",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أنشأه",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="production_orders",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "أمر إنتاج"
        verbose_name_plural = "أوامر الإنتاج"
        ordering = ["-start_date", "-pk"]

    def __str__(self):
        return f"{self.number} - {self.product.name}"

    @property
    def is_open(self):
        return self.status in (self.STATUS_PLANNED, self.STATUS_IN_PROGRESS)

    def component_requirements(self):
        if not self.bom:
            return []
        rows = []
        for line in self.bom.lines.select_related("component"):
            rows.append(
                {
                    "component": line.component,
                    "per_unit": line.quantity,
                    "required": line.quantity * self.quantity,
                }
            )
        return rows
