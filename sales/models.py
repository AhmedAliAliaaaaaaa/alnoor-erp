from decimal import Decimal

from django.conf import settings
from django.db import models


class Customer(models.Model):
    name = models.CharField("اسم العميل", max_length=150)
    contact_person = models.CharField("الشخص المسؤول", max_length=120, blank=True)
    phone = models.CharField("الهاتف", max_length=30, blank=True)
    email = models.EmailField("البريد الإلكتروني", blank=True)
    address = models.CharField("العنوان", max_length=255, blank=True)
    payment_terms_days = models.PositiveIntegerField("شروط الدفع (أيام)", default=30)
    credit_limit = models.DecimalField(
        "حد الائتمان", max_digits=14, decimal_places=2, default=Decimal("0.00")
    )
    is_active = models.BooleanField("نشط", default=True)
    notes = models.CharField("ملاحظات", max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "عميل"
        verbose_name_plural = "العملاء"
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def open_balance(self):
        from django.db.models import Sum

        total = self.invoices.exclude(status=Invoice.STATUS_VOID).aggregate(
            total=Sum("total"), paid=Sum("paid_amount")
        )
        return (total["total"] or Decimal("0")) - (total["paid"] or Decimal("0"))


class Quote(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_SENT = "sent"
    STATUS_ACCEPTED = "accepted"
    STATUS_REJECTED = "rejected"
    STATUS_EXPIRED = "expired"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "مسودة"),
        (STATUS_SENT, "مرسل"),
        (STATUS_ACCEPTED, "مقبول"),
        (STATUS_REJECTED, "مرفوض"),
        (STATUS_EXPIRED, "منتهي"),
    ]
    number = models.CharField("رقم العرض", max_length=30, unique=True)
    customer = models.ForeignKey(
        Customer, verbose_name="العميل", on_delete=models.PROTECT, related_name="quotes"
    )
    date = models.DateField("التاريخ")
    valid_until = models.DateField("صالح حتى", null=True, blank=True)
    status = models.CharField("الحالة", max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    subtotal = models.DecimalField("الإجمالي قبل الضريبة", max_digits=16, decimal_places=2, default=0)
    tax = models.DecimalField("الضريبة", max_digits=16, decimal_places=2, default=0)
    total = models.DecimalField("الإجمالي", max_digits=16, decimal_places=2, default=0)
    notes = models.CharField("ملاحظات", max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أنشأه",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="quotes",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "عرض سعر"
        verbose_name_plural = "عروض الأسعار"
        ordering = ["-date", "-pk"]

    def __str__(self):
        return f"{self.number} - {self.customer.name}"


class QuoteLine(models.Model):
    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey("inventory.Product", verbose_name="المنتج", on_delete=models.PROTECT)
    description = models.CharField("الوصف", max_length=255, blank=True)
    quantity = models.DecimalField("الكمية", max_digits=14, decimal_places=2)
    unit_price = models.DecimalField("سعر الوحدة", max_digits=14, decimal_places=2)
    discount = models.DecimalField("الخصم", max_digits=14, decimal_places=2, default=0)
    tax_rate = models.DecimalField("نسبة الضريبة", max_digits=5, decimal_places=2, default=0)
    line_total = models.DecimalField("إجمالي البند", max_digits=16, decimal_places=2, default=0)

    class Meta:
        verbose_name = "بند عرض سعر"
        verbose_name_plural = "بنود عروض الأسعار"

    def __str__(self):
        return f"{self.quote.number} - {self.product.name}"


class SalesOrder(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_CONFIRMED = "confirmed"
    STATUS_PARTIAL = "partially_delivered"
    STATUS_DELIVERED = "delivered"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "مسودة"),
        (STATUS_CONFIRMED, "مؤكد"),
        (STATUS_PARTIAL, "تسليم جزئي"),
        (STATUS_DELIVERED, "مسلّم"),
        (STATUS_CANCELLED, "ملغى"),
    ]
    number = models.CharField("رقم الأمر", max_length=30, unique=True)
    customer = models.ForeignKey(
        Customer, verbose_name="العميل", on_delete=models.PROTECT, related_name="orders"
    )
    quote = models.ForeignKey(
        Quote,
        verbose_name="عرض السعر",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
    )
    date = models.DateField("التاريخ")
    status = models.CharField("الحالة", max_length=25, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    subtotal = models.DecimalField("الإجمالي قبل الضريبة", max_digits=16, decimal_places=2, default=0)
    tax = models.DecimalField("الضريبة", max_digits=16, decimal_places=2, default=0)
    total = models.DecimalField("الإجمالي", max_digits=16, decimal_places=2, default=0)
    notes = models.CharField("ملاحظات", max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أنشأه",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sales_orders",
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أكّده",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="confirmed_sales_orders",
    )
    confirmed_at = models.DateTimeField("تاريخ التأكيد", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "أمر بيع"
        verbose_name_plural = "أوامر البيع"
        ordering = ["-date", "-pk"]

    def __str__(self):
        return f"{self.number} - {self.customer.name}"

    @property
    def is_open(self):
        return self.status in (self.STATUS_CONFIRMED, self.STATUS_PARTIAL)

    @property
    def delivered_total(self):
        return sum((line.delivered_qty for line in self.lines.all()), Decimal("0"))

    @property
    def invoiced_total(self):
        return sum((line.invoiced_qty for line in self.lines.all()), Decimal("0"))


class SalesOrderLine(models.Model):
    order = models.ForeignKey(SalesOrder, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey("inventory.Product", verbose_name="المنتج", on_delete=models.PROTECT)
    description = models.CharField("الوصف", max_length=255, blank=True)
    quantity = models.DecimalField("الكمية", max_digits=14, decimal_places=2)
    delivered_qty = models.DecimalField("المسلّم", max_digits=14, decimal_places=2, default=0)
    invoiced_qty = models.DecimalField("المفوتر", max_digits=14, decimal_places=2, default=0)
    unit_price = models.DecimalField("سعر الوحدة", max_digits=14, decimal_places=2)
    discount = models.DecimalField("الخصم", max_digits=14, decimal_places=2, default=0)
    tax_rate = models.DecimalField("نسبة الضريبة", max_digits=5, decimal_places=2, default=0)
    line_total = models.DecimalField("إجمالي البند", max_digits=16, decimal_places=2, default=0)

    class Meta:
        verbose_name = "بند أمر بيع"
        verbose_name_plural = "بنود أوامر البيع"

    def __str__(self):
        return f"{self.order.number} - {self.product.name}"

    @property
    def remaining_delivery(self):
        return max(self.quantity - self.delivered_qty, Decimal("0"))

    @property
    def remaining_invoice(self):
        return max(self.delivered_qty - self.invoiced_qty, Decimal("0"))


class Delivery(models.Model):
    number = models.CharField("رقم التسليم", max_length=30, unique=True)
    order = models.ForeignKey(
        SalesOrder, verbose_name="أمر البيع", on_delete=models.PROTECT, related_name="deliveries"
    )
    warehouse = models.ForeignKey(
        "inventory.Warehouse", verbose_name="المستودع", on_delete=models.PROTECT, related_name="deliveries"
    )
    date = models.DateField("التاريخ")
    notes = models.CharField("ملاحظات", max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أنشأه",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="deliveries",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "مذكرة تسليم"
        verbose_name_plural = "مذكرات التسليم"
        ordering = ["-date", "-pk"]

    def __str__(self):
        return self.number

    @property
    def total_quantity(self):
        return sum((line.quantity for line in self.lines.all()), Decimal("0"))


class DeliveryLine(models.Model):
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name="lines")
    order_line = models.ForeignKey(SalesOrderLine, on_delete=models.PROTECT, related_name="delivery_lines")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT)
    quantity = models.DecimalField("الكمية", max_digits=14, decimal_places=2)

    class Meta:
        verbose_name = "بند تسليم"
        verbose_name_plural = "بنود التسليم"

    def __str__(self):
        return f"{self.delivery.number} - {self.product.name}"


class Invoice(models.Model):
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
    customer = models.ForeignKey(
        Customer, verbose_name="العميل", on_delete=models.PROTECT, related_name="invoices"
    )
    order = models.ForeignKey(
        SalesOrder,
        verbose_name="أمر البيع",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoices",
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
        related_name="sales_invoices",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أنشأها",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="invoices",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "فاتورة بيع"
        verbose_name_plural = "فواتير البيع"
        ordering = ["-date", "-pk"]

    def __str__(self):
        return f"{self.number} - {self.customer.name}"

    @property
    def amount_due(self):
        return max(self.total - self.paid_amount, Decimal("0"))

    @property
    def is_overdue(self):
        from django.utils import timezone

        return self.status != self.STATUS_PAID and self.status != self.STATUS_VOID and self.due_date < timezone.localdate()


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    product = models.ForeignKey("inventory.Product", verbose_name="المنتج", on_delete=models.PROTECT)
    description = models.CharField("الوصف", max_length=255, blank=True)
    quantity = models.DecimalField("الكمية", max_digits=14, decimal_places=2)
    unit_price = models.DecimalField("سعر الوحدة", max_digits=14, decimal_places=2)
    tax_rate = models.DecimalField("نسبة الضريبة", max_digits=5, decimal_places=2, default=0)
    line_total = models.DecimalField("الإجمالي", max_digits=16, decimal_places=2, default=0)

    class Meta:
        verbose_name = "بند فاتورة بيع"
        verbose_name_plural = "بنود فواتير البيع"

    def __str__(self):
        return f"{self.invoice.number} - {self.product.name}"
