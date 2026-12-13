from decimal import Decimal

from django.conf import settings
from django.db import models


class Supplier(models.Model):
    name = models.CharField("اسم المورد", max_length=150)
    contact_person = models.CharField("الشخص المسؤول", max_length=120, blank=True)
    phone = models.CharField("الهاتف", max_length=30, blank=True)
    email = models.EmailField("البريد الإلكتروني", blank=True)
    address = models.CharField("العنوان", max_length=255, blank=True)
    payment_terms_days = models.PositiveIntegerField("شروط الدفع (أيام)", default=30)
    is_active = models.BooleanField("نشط", default=True)
    notes = models.CharField("ملاحظات", max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "مورد"
        verbose_name_plural = "الموردون"
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def open_balance(self):
        from django.db.models import Sum

        total = self.bills.exclude(status=SupplierBill.STATUS_VOID).aggregate(
            total=Sum("total"), paid=Sum("paid_amount")
        )
        return (total["total"] or Decimal("0")) - (total["paid"] or Decimal("0"))


class SupplierProduct(models.Model):
    supplier = models.ForeignKey(
        Supplier, verbose_name="المورد", on_delete=models.CASCADE, related_name="products"
    )
    product = models.ForeignKey(
        "inventory.Product", verbose_name="المنتج", on_delete=models.CASCADE, related_name="suppliers"
    )
    price = models.DecimalField("سعر التوريد", max_digits=14, decimal_places=2)
    lead_time_days = models.PositiveIntegerField("مدة التوريد (أيام)", default=3)

    class Meta:
        verbose_name = "منتج مورد"
        verbose_name_plural = "منتجات الموردين"
        unique_together = ("supplier", "product")

    def __str__(self):
        return f"{self.supplier.name} - {self.product.name}"


class PurchaseOrder(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_SENT = "sent"
    STATUS_PARTIAL = "partial"
    STATUS_RECEIVED = "received"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "مسودة"),
        (STATUS_PENDING, "بانتظار الاعتماد"),
        (STATUS_APPROVED, "معتمد"),
        (STATUS_SENT, "مرسل"),
        (STATUS_PARTIAL, "مستلم جزئياً"),
        (STATUS_RECEIVED, "مستلم"),
        (STATUS_CANCELLED, "ملغى"),
    ]
    number = models.CharField("رقم الأمر", max_length=30, unique=True)
    supplier = models.ForeignKey(
        Supplier, verbose_name="المورد", on_delete=models.PROTECT, related_name="orders"
    )
    date = models.DateField("التاريخ")
    status = models.CharField("الحالة", max_length=25, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    subtotal = models.DecimalField("الإجمالي قبل الضريبة", max_digits=16, decimal_places=2, default=0)
    tax = models.DecimalField("الضريبة", max_digits=16, decimal_places=2, default=0)
    total = models.DecimalField("الإجمالي", max_digits=16, decimal_places=2, default=0)
    requires_approval = models.BooleanField("يحتاج اعتماداً", default=False)
    notes = models.CharField("ملاحظات", max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أنشأه",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="purchase_orders",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="اعتمده",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_purchase_orders",
    )
    approved_at = models.DateTimeField("تاريخ الاعتماد", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "أمر شراء"
        verbose_name_plural = "أوامر الشراء"
        ordering = ["-date", "-pk"]

    def __str__(self):
        return f"{self.number} - {self.supplier.name}"

    @property
    def is_editable(self):
        return self.status == self.STATUS_DRAFT

    @property
    def received_total(self):
        return sum((line.received_qty for line in self.lines.all()), Decimal("0"))

    @property
    def billed_total(self):
        return sum((line.billed_qty for line in self.lines.all()), Decimal("0"))


class PurchaseOrderLine(models.Model):
    order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey("inventory.Product", verbose_name="المنتج", on_delete=models.PROTECT)
    description = models.CharField("الوصف", max_length=255, blank=True)
    quantity = models.DecimalField("الكمية", max_digits=14, decimal_places=2)
    received_qty = models.DecimalField("المستلم", max_digits=14, decimal_places=2, default=0)
    billed_qty = models.DecimalField("المفوتر", max_digits=14, decimal_places=2, default=0)
    unit_price = models.DecimalField("سعر الوحدة", max_digits=14, decimal_places=2)
    discount = models.DecimalField("الخصم", max_digits=14, decimal_places=2, default=0)
    tax_rate = models.DecimalField("نسبة الضريبة", max_digits=5, decimal_places=2, default=0)
    line_total = models.DecimalField("إجمالي البند", max_digits=16, decimal_places=2, default=0)

    class Meta:
        verbose_name = "بند أمر شراء"
        verbose_name_plural = "بنود أوامر الشراء"

    def __str__(self):
        return f"{self.order.number} - {self.product.name}"

    @property
    def remaining_receipt(self):
        return max(self.quantity - self.received_qty, Decimal("0"))

    @property
    def remaining_bill(self):
        return max(self.received_qty - self.billed_qty, Decimal("0"))


class GoodsReceipt(models.Model):
    number = models.CharField("رقم الاستلام", max_length=30, unique=True)
    order = models.ForeignKey(
        PurchaseOrder, verbose_name="أمر الشراء", on_delete=models.PROTECT, related_name="receipts"
    )
    warehouse = models.ForeignKey(
        "inventory.Warehouse", verbose_name="المستودع", on_delete=models.PROTECT, related_name="goods_receipts"
    )
    date = models.DateField("التاريخ")
    notes = models.CharField("ملاحظات", max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أنشأه",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="goods_receipts",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "محضر استلام"
        verbose_name_plural = "محاضر الاستلام"
        ordering = ["-date", "-pk"]

    def __str__(self):
        return self.number

    @property
    def total_quantity(self):
        return sum((line.quantity for line in self.lines.all()), Decimal("0"))


class GoodsReceiptLine(models.Model):
    receipt = models.ForeignKey(GoodsReceipt, on_delete=models.CASCADE, related_name="lines")
    order_line = models.ForeignKey(PurchaseOrderLine, on_delete=models.PROTECT, related_name="receipt_lines")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT)
    quantity = models.DecimalField("الكمية", max_digits=14, decimal_places=2)

    class Meta:
        verbose_name = "بند استلام"
        verbose_name_plural = "بنود الاستلام"

    def __str__(self):
        return f"{self.receipt.number} - {self.product.name}"


class SupplierBill(models.Model):
    STATUS_UNPAID = "unpaid"
    STATUS_PARTIAL = "partial"
    STATUS_PAID = "paid"
    STATUS_VOID = "void"
    STATUS_CHOICES = [
        (STATUS_UNPAID, "غير مدفوعة"),
        (STATUS_PARTIAL, "مدفوعة جزئياً"),
        (STATUS_PAID, "مدفوعة"),
        (STATUS_VOID, "ملغاة"),
    ]
    number = models.CharField("رقم الفاتورة", max_length=30, unique=True)
    supplier = models.ForeignKey(
        Supplier, verbose_name="المورد", on_delete=models.PROTECT, related_name="bills"
    )
    order = models.ForeignKey(
        PurchaseOrder,
        verbose_name="أمر الشراء",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="bills",
    )
    date = models.DateField("تاريخ الفاتورة")
    due_date = models.DateField("تاريخ الاستحقاق")
    status = models.CharField("الحالة", max_length=20, choices=STATUS_CHOICES, default=STATUS_UNPAID)
    subtotal = models.DecimalField("الإجمالي قبل الضريبة", max_digits=16, decimal_places=2, default=0)
    tax = models.DecimalField("الضريبة", max_digits=16, decimal_places=2, default=0)
    total = models.DecimalField("الإجمالي", max_digits=16, decimal_places=2, default=0)
    paid_amount = models.DecimalField("المدفوع", max_digits=16, decimal_places=2, default=0)
    notes = models.CharField("ملاحظات", max_length=255, blank=True)
    journal_entry = models.ForeignKey(
        "accounting.JournalEntry",
        verbose_name="القيد",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="supplier_bills",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أنشأها",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="supplier_bills",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "فاتورة مورد"
        verbose_name_plural = "فواتير الموردين"
        ordering = ["-date", "-pk"]

    def __str__(self):
        return f"{self.number} - {self.supplier.name}"

    @property
    def amount_due(self):
        return max(self.total - self.paid_amount, Decimal("0"))

    @property
    def is_overdue(self):
        from django.utils import timezone

        return self.status not in (self.STATUS_PAID, self.STATUS_VOID) and self.due_date < timezone.localdate()


class SupplierBillLine(models.Model):
    bill = models.ForeignKey(SupplierBill, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey("inventory.Product", verbose_name="المنتج", on_delete=models.PROTECT)
    description = models.CharField("الوصف", max_length=255, blank=True)
    quantity = models.DecimalField("الكمية", max_digits=14, decimal_places=2)
    unit_price = models.DecimalField("سعر الوحدة", max_digits=14, decimal_places=2)
    tax_rate = models.DecimalField("نسبة الضريبة", max_digits=5, decimal_places=2, default=0)
    line_total = models.DecimalField("الإجمالي", max_digits=16, decimal_places=2, default=0)

    class Meta:
        verbose_name = "بند فاتورة مورد"
        verbose_name_plural = "بنود فواتير الموردين"

    def __str__(self):
        return f"{self.bill.number} - {self.product.name}"
