from decimal import Decimal

from django.conf import settings
from django.db import models


class Account(models.Model):
    TYPE_ASSET = "asset"
    TYPE_LIABILITY = "liability"
    TYPE_EQUITY = "equity"
    TYPE_REVENUE = "revenue"
    TYPE_EXPENSE = "expense"
    TYPE_CHOICES = [
        (TYPE_ASSET, "أصول"),
        (TYPE_LIABILITY, "خصوم"),
        (TYPE_EQUITY, "حقوق ملكية"),
        (TYPE_REVENUE, "إيرادات"),
        (TYPE_EXPENSE, "مصروفات"),
    ]
    code = models.CharField("رمز الحساب", max_length=20, unique=True)
    name = models.CharField("اسم الحساب", max_length=150)
    account_type = models.CharField("النوع", max_length=20, choices=TYPE_CHOICES)
    parent = models.ForeignKey(
        "self",
        verbose_name="الحساب الأب",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="children",
    )
    is_active = models.BooleanField("نشط", default=True)
    description = models.CharField("الوصف", max_length=255, blank=True)

    class Meta:
        verbose_name = "حساب"
        verbose_name_plural = "دليل الحسابات"
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} - {self.name}"

    @property
    def debit_total(self):
        return self.lines.aggregate(total=models.Sum("debit"))["total"] or Decimal("0")

    @property
    def credit_total(self):
        return self.lines.aggregate(total=models.Sum("credit"))["total"] or Decimal("0")

    @property
    def natural_balance(self):
        if self.account_type in (self.TYPE_ASSET, self.TYPE_EXPENSE):
            return self.debit_total - self.credit_total
        return self.credit_total - self.debit_total


class JournalEntry(models.Model):
    STATUS_POSTED = "posted"
    STATUS_VOID = "void"
    STATUS_CHOICES = [(STATUS_POSTED, "مرحّل"), (STATUS_VOID, "ملغى/معكوس")]
    number = models.CharField("رقم القيد", max_length=30, unique=True)
    date = models.DateField("التاريخ")
    description = models.CharField("البيان", max_length=255)
    reference_type = models.CharField("نوع المستند المصدر", max_length=50, blank=True)
    reference_id = models.CharField("معرف المستند المصدر", max_length=50, blank=True)
    reference_number = models.CharField("رقم المستند المصدر", max_length=50, blank=True)
    status = models.CharField("الحالة", max_length=20, choices=STATUS_CHOICES, default=STATUS_POSTED)
    reversal_entry = models.ForeignKey(
        "self",
        verbose_name="القيد العكسي",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reversed_from",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أنشأه",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="journal_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "قيد يومية"
        verbose_name_plural = "قيود اليومية"
        ordering = ["-date", "-pk"]

    def __str__(self):
        return f"{self.number} - {self.description}"

    @property
    def total_debit(self):
        return self.lines.aggregate(total=models.Sum("debit"))["total"] or Decimal("0")

    @property
    def total_credit(self):
        return self.lines.aggregate(total=models.Sum("credit"))["total"] or Decimal("0")

    @property
    def is_balanced(self):
        return self.total_debit == self.total_credit


class JournalLine(models.Model):
    entry = models.ForeignKey(
        JournalEntry, verbose_name="القيد", on_delete=models.CASCADE, related_name="lines"
    )
    account = models.ForeignKey(
        Account, verbose_name="الحساب", on_delete=models.PROTECT, related_name="lines"
    )
    debit = models.DecimalField("مدين", max_digits=16, decimal_places=2, default=Decimal("0.00"))
    credit = models.DecimalField("دائن", max_digits=16, decimal_places=2, default=Decimal("0.00"))
    description = models.CharField("البيان", max_length=255, blank=True)

    class Meta:
        verbose_name = "بند قيد"
        verbose_name_plural = "بنود القيود"

    def __str__(self):
        return f"{self.entry.number} - {self.account.code}"


class Payment(models.Model):
    TYPE_CUSTOMER = "customer"
    TYPE_SUPPLIER = "supplier"
    TYPE_CHOICES = [(TYPE_CUSTOMER, "تحصيل من عميل"), (TYPE_SUPPLIER, "دفعة لمورد")]
    METHOD_CASH = "cash"
    METHOD_BANK = "bank"
    METHOD_CHOICES = [(METHOD_CASH, "نقداً"), (METHOD_BANK, "بنك")]

    number = models.CharField("رقم الدفعة", max_length=30, unique=True)
    payment_type = models.CharField("النوع", max_length=20, choices=TYPE_CHOICES)
    party_id = models.PositiveIntegerField("معرف الطرف")
    party_name = models.CharField("اسم الطرف", max_length=150)
    date = models.DateField("التاريخ")
    amount = models.DecimalField("المبلغ", max_digits=16, decimal_places=2)
    method = models.CharField("طريقة الدفع", max_length=20, choices=METHOD_CHOICES, default=METHOD_CASH)
    account = models.ForeignKey(
        Account, verbose_name="حساب الصندوق/البنك", on_delete=models.PROTECT, related_name="payments"
    )
    notes = models.CharField("ملاحظات", max_length=255, blank=True)
    journal_entry = models.ForeignKey(
        JournalEntry,
        verbose_name="القيد",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="payments",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أنشأه",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="payments",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "دفعة"
        verbose_name_plural = "الدفعات"
        ordering = ["-date", "-pk"]

    def __str__(self):
        return f"{self.number} - {self.party_name}"

    @property
    def allocated_total(self):
        return self.allocations.aggregate(total=models.Sum("amount"))["total"] or Decimal("0")

    @property
    def unallocated_total(self):
        return self.amount - self.allocated_total


class PaymentAllocation(models.Model):
    DOC_INVOICE = "invoice"
    DOC_BILL = "bill"
    DOC_CHOICES = [(DOC_INVOICE, "فاتورة بيع"), (DOC_BILL, "فاتورة مورد")]

    payment = models.ForeignKey(
        Payment, verbose_name="الدفعة", on_delete=models.CASCADE, related_name="allocations"
    )
    document_type = models.CharField("نوع المستند", max_length=20, choices=DOC_CHOICES)
    document_id = models.PositiveIntegerField("معرف المستند")
    document_number = models.CharField("رقم المستند", max_length=30)
    amount = models.DecimalField("المبلغ المخصص", max_digits=16, decimal_places=2)

    class Meta:
        verbose_name = "توزيع دفعة"
        verbose_name_plural = "توزيعات الدفعات"

    def __str__(self):
        return f"{self.payment.number} → {self.document_number}: {self.amount}"
