from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models, transaction

MODULES = [
    ("core", "النواة والمستخدمون"),
    ("inventory", "المخزون"),
    ("sales", "المبيعات"),
    ("purchases", "المشتريات"),
    ("accounting", "المحاسبة"),
    ("hr", "الموارد البشرية"),
    ("production", "الإنتاج والخدمات"),
    ("reports", "التقارير"),
]

ACTIONS = [
    ("view", "عرض"),
    ("create", "إنشاء"),
    ("edit", "تعديل"),
    ("approve", "اعتماد"),
    ("delete", "حذف"),
]


class Role(models.Model):
    name = models.CharField("اسم الدور", max_length=80, unique=True)
    slug = models.SlugField("المعرف", max_length=80, unique=True)
    description = models.CharField("الوصف", max_length=255, blank=True)
    is_system = models.BooleanField("دور نظام", default=False)

    class Meta:
        verbose_name = "دور"
        verbose_name_plural = "الأدوار"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def set_permissions(self, allowed_codes):
        """allowed_codes: set of 'module.action' strings."""
        for module, _ in MODULES:
            for action, _ in ACTIONS:
                code = f"{module}.{action}"
                RolePermission.objects.update_or_create(
                    role=self,
                    module=module,
                    action=action,
                    defaults={"allowed": code in allowed_codes},
                )

    def allowed_codes(self):
        return set(
            self.permissions.filter(allowed=True).values_list("module", "action")
        )


class RolePermission(models.Model):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="permissions")
    module = models.CharField("الوحدة", max_length=30, choices=MODULES)
    action = models.CharField("الإجراء", max_length=20, choices=ACTIONS)
    allowed = models.BooleanField("مسموح", default=False)

    class Meta:
        verbose_name = "صلاحية"
        verbose_name_plural = "الصلاحيات"
        unique_together = ("role", "module", "action")

    def __str__(self):
        return f"{self.role} - {self.module}.{self.action}"


class User(AbstractUser):
    role = models.ForeignKey(
        Role,
        verbose_name="الدور",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="users",
    )
    phone = models.CharField("الهاتف", max_length=30, blank=True)
    is_locked = models.BooleanField("مقفل", default=False)
    failed_login_attempts = models.PositiveIntegerField("محاولات دخول فاشلة", default=0)

    class Meta:
        verbose_name = "مستخدم"
        verbose_name_plural = "المستخدمون"
        ordering = ["first_name", "username"]

    @property
    def display_name(self):
        return self.get_full_name() or self.username

    @property
    def role_label(self):
        return self.role.name if self.role else "بدون دور"

    def can(self, module, action):
        if not self.is_authenticated:
            return False
        if self.is_superuser:
            return True
        if not self.role_id:
            return False
        return self.role.permissions.filter(
            module=module, action=action, allowed=True
        ).exists()

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.is_locked = False
        super().save(*args, **kwargs)


class CompanySettings(models.Model):
    name = models.CharField("اسم الشركة", max_length=150, default="شركة النور التجارية")
    address = models.CharField("العنوان", max_length=255, blank=True)
    phone = models.CharField("الهاتف", max_length=30, blank=True)
    email = models.EmailField("البريد الإلكتروني", blank=True)
    currency = models.CharField("العملة", max_length=10, default="ر.س")
    tax_rate = models.DecimalField(
        "نسبة الضريبة %", max_digits=5, decimal_places=2, default=Decimal("15.00")
    )
    fiscal_year_start = models.DateField("بداية السنة المالية", null=True, blank=True)
    po_approval_threshold = models.DecimalField(
        "حد اعتماد أمر الشراء",
        max_digits=14,
        decimal_places=2,
        default=Decimal("5000.00"),
    )
    quote_prefix = models.CharField(max_length=10, default="QT-")
    order_prefix = models.CharField(max_length=10, default="SO-")
    delivery_prefix = models.CharField(max_length=10, default="DN-")
    invoice_prefix = models.CharField(max_length=10, default="INV-")
    po_prefix = models.CharField(max_length=10, default="PO-")
    receipt_prefix = models.CharField(max_length=10, default="GRN-")
    bill_prefix = models.CharField(max_length=10, default="BILL-")
    payment_prefix = models.CharField(max_length=10, default="PAY-")
    journal_prefix = models.CharField(max_length=10, default="JE-")
    payroll_prefix = models.CharField(max_length=10, default="PR-")
    production_prefix = models.CharField(max_length=10, default="PROD-")

    class Meta:
        verbose_name = "إعدادات الشركة"
        verbose_name_plural = "إعدادات الشركة"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class DocumentSequence(models.Model):
    doc_type = models.CharField("نوع المستند", max_length=30, unique=True)
    prefix = models.CharField("البادئة", max_length=10, default="")
    next_number = models.PositiveIntegerField("الرقم التالي", default=1)

    class Meta:
        verbose_name = "تسلسل مستند"
        verbose_name_plural = "تسلسلات المستندات"

    def __str__(self):
        return f"{self.doc_type}: {self.prefix}{self.next_number:05d}"

    @classmethod
    def next_number_for(cls, doc_type, prefix):
        with transaction.atomic():
            seq, _ = cls.objects.get_or_create(
                doc_type=doc_type, defaults={"prefix": prefix, "next_number": 1}
            )
            seq = cls.objects.select_for_update().get(pk=seq.pk)
            number = seq.next_number
            seq.next_number = number + 1
            seq.save(update_fields=["next_number"])
        return f"{seq.prefix}{number:05d}"


class AuditLog(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="المستخدم",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    action = models.CharField("الإجراء", max_length=80)
    model_name = models.CharField("الجدول", max_length=80, blank=True)
    object_id = models.CharField("معرف السجل", max_length=80, blank=True)
    details = models.TextField("التفاصيل", blank=True)
    ip_address = models.GenericIPAddressField("عنوان IP", null=True, blank=True)
    created_at = models.DateTimeField("التاريخ", auto_now_add=True)

    class Meta:
        verbose_name = "سجل تدقيق"
        verbose_name_plural = "سجل التدقيق"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} - {self.user} - {self.action}"


def validate_balanced(lines):
    debit = sum((line.get("debit") or Decimal("0")) for line in lines)
    credit = sum((line.get("credit") or Decimal("0")) for line in lines)
    if debit != credit:
        raise ValidationError("القيد غير متوازن: المدين لا يساوي الدائن.")
