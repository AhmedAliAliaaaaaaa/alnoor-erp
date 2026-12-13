
from django.conf import settings
from django.db import models


class Department(models.Model):
    name = models.CharField("اسم القسم", max_length=120, unique=True)
    manager = models.CharField("مدير القسم", max_length=120, blank=True)
    notes = models.CharField("ملاحظات", max_length=255, blank=True)

    class Meta:
        verbose_name = "قسم"
        verbose_name_plural = "الأقسام"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Employee(models.Model):
    STATUS_ACTIVE = "active"
    STATUS_LEAVE = "on_leave"
    STATUS_TERMINATED = "terminated"
    STATUS_CHOICES = [
        (STATUS_ACTIVE, "على رأس العمل"),
        (STATUS_LEAVE, "في إجازة"),
        (STATUS_TERMINATED, "منتهي الخدمة"),
    ]
    number = models.CharField("الرقم الوظيفي", max_length=20, unique=True)
    name = models.CharField("اسم الموظف", max_length=150)
    national_id = models.CharField("الهوية / الإقامة", max_length=30, blank=True)
    phone = models.CharField("الهاتف", max_length=30, blank=True)
    email = models.EmailField("البريد الإلكتروني", blank=True)
    department = models.ForeignKey(
        Department, verbose_name="القسم", null=True, blank=True, on_delete=models.SET_NULL, related_name="employees"
    )
    job_title = models.CharField("المسمى الوظيفي", max_length=120)
    hire_date = models.DateField("تاريخ التعيين")
    basic_salary = models.DecimalField("الراتب الأساسي", max_digits=14, decimal_places=2, default=0)
    housing_allowance = models.DecimalField("بدل السكن", max_digits=14, decimal_places=2, default=0)
    transport_allowance = models.DecimalField("بدل النقل", max_digits=14, decimal_places=2, default=0)
    other_allowance = models.DecimalField("بدلات أخرى", max_digits=14, decimal_places=2, default=0)
    fixed_deduction = models.DecimalField("خصومات ثابتة", max_digits=14, decimal_places=2, default=0)
    bank_account = models.CharField("الحساب البنكي (IBAN)", max_length=40, blank=True)
    status = models.CharField("الحالة", max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="حساب المستخدم",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="employee_profile",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "موظف"
        verbose_name_plural = "الموظفون"
        ordering = ["number"]

    def __str__(self):
        return f"{self.number} - {self.name}"

    @property
    def total_allowances(self):
        return self.housing_allowance + self.transport_allowance + self.other_allowance

    @property
    def gross_salary(self):
        return self.basic_salary + self.total_allowances

    @property
    def is_active_employee(self):
        return self.status in (self.STATUS_ACTIVE, self.STATUS_LEAVE)


class SalaryComponent(models.Model):
    KIND_EARNING = "earning"
    KIND_DEDUCTION = "deduction"
    KIND_CHOICES = [(KIND_EARNING, "استحقاق"), (KIND_DEDUCTION, "استقطاع")]
    name = models.CharField("اسم البند", max_length=120)
    kind = models.CharField("النوع", max_length=20, choices=KIND_CHOICES)
    default_amount = models.DecimalField("القيمة الافتراضية", max_digits=14, decimal_places=2, default=0)
    is_active = models.BooleanField("نشط", default=True)

    class Meta:
        verbose_name = "بند راتب"
        verbose_name_plural = "بنود الرواتب"
        ordering = ["kind", "name"]

    def __str__(self):
        return f"{self.name} ({self.get_kind_display()})"


class EmployeeSalaryItem(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="salary_items")
    component = models.ForeignKey(SalaryComponent, on_delete=models.PROTECT, related_name="employee_items")
    amount = models.DecimalField("المبلغ", max_digits=14, decimal_places=2, default=0)
    notes = models.CharField("ملاحظات", max_length=255, blank=True)

    class Meta:
        verbose_name = "بند راتب موظف"
        verbose_name_plural = "بنود رواتب الموظفين"
        unique_together = ("employee", "component")

    def __str__(self):
        return f"{self.employee.name} - {self.component.name}"


class LeaveType(models.Model):
    name = models.CharField("نوع الإجازة", max_length=80, unique=True)
    paid = models.BooleanField("مدفوعة", default=True)
    max_days_per_year = models.PositiveIntegerField("الحد السنوي (أيام)", default=30)

    class Meta:
        verbose_name = "نوع إجازة"
        verbose_name_plural = "أنواع الإجازات"
        ordering = ["name"]

    def __str__(self):
        return self.name


class LeaveRequest(models.Model):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_PENDING, "بانتظار الموافقة"),
        (STATUS_APPROVED, "معتمدة"),
        (STATUS_REJECTED, "مرفوضة"),
        (STATUS_CANCELLED, "ملغاة"),
    ]
    number = models.CharField("رقم الطلب", max_length=30, unique=True)
    employee = models.ForeignKey(Employee, verbose_name="الموظف", on_delete=models.PROTECT, related_name="leaves")
    leave_type = models.ForeignKey(LeaveType, verbose_name="نوع الإجازة", on_delete=models.PROTECT, related_name="requests")
    date_from = models.DateField("من تاريخ")
    date_to = models.DateField("إلى تاريخ")
    days = models.DecimalField("عدد الأيام", max_digits=6, decimal_places=2, default=0)
    reason = models.CharField("السبب", max_length=255, blank=True)
    status = models.CharField("الحالة", max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="اعتمدها",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_leaves",
    )
    approved_at = models.DateTimeField("تاريخ الاعتماد", null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أنشأها",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="leave_requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "طلب إجازة"
        verbose_name_plural = "طلبات الإجازات"
        ordering = ["-date_from", "-pk"]

    def __str__(self):
        return f"{self.number} - {self.employee.name}"

    @property
    def is_unpaid(self):
        return not self.leave_type.paid


class PayrollRun(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_REVIEW = "review"
    STATUS_APPROVED = "approved"
    STATUS_POSTED = "posted"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "مسودة"),
        (STATUS_REVIEW, "مراجعة"),
        (STATUS_APPROVED, "معتمد"),
        (STATUS_POSTED, "مرحّل"),
        (STATUS_CANCELLED, "ملغى"),
    ]
    number = models.CharField("رقم المسير", max_length=30, unique=True)
    period_start = models.DateField("بداية الفترة")
    period_end = models.DateField("نهاية الفترة")
    status = models.CharField("الحالة", max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    employees_count = models.PositiveIntegerField("عدد الموظفين", default=0)
    total_gross = models.DecimalField("إجمالي الاستحقاقات", max_digits=16, decimal_places=2, default=0)
    total_deductions = models.DecimalField("إجمالي الاستقطاعات", max_digits=16, decimal_places=2, default=0)
    total_net = models.DecimalField("إجمالي الصافي", max_digits=16, decimal_places=2, default=0)
    journal_entry = models.ForeignKey(
        "accounting.JournalEntry",
        verbose_name="قيد الرواتب",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="payroll_runs",
    )
    notes = models.CharField("ملاحظات", max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="أنشأه",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="payroll_runs",
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="اعتمده",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_payroll_runs",
    )
    approved_at = models.DateTimeField("تاريخ الاعتماد", null=True, blank=True)
    posted_at = models.DateTimeField("تاريخ الترحيل", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "مسير رواتب"
        verbose_name_plural = "مسيرات الرواتب"
        ordering = ["-period_start", "-pk"]

    def __str__(self):
        return f"{self.number} ({self.period_start} → {self.period_end})"

    @property
    def is_editable(self):
        return self.status in (self.STATUS_DRAFT, self.STATUS_REVIEW)


class Payslip(models.Model):
    payroll = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name="payslips")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="payslips")
    basic_salary = models.DecimalField("الراتب الأساسي", max_digits=14, decimal_places=2, default=0)
    allowances = models.DecimalField("البدلات", max_digits=14, decimal_places=2, default=0)
    other_earnings = models.DecimalField("استحقاقات أخرى", max_digits=14, decimal_places=2, default=0)
    deductions = models.DecimalField("استقطاعات", max_digits=14, decimal_places=2, default=0)
    unpaid_leave_days = models.DecimalField("أيام إجازة غير مدفوعة", max_digits=6, decimal_places=2, default=0)
    leave_deduction = models.DecimalField("خصم الإجازات", max_digits=14, decimal_places=2, default=0)
    gross = models.DecimalField("إجمالي الاستحقاق", max_digits=14, decimal_places=2, default=0)
    net = models.DecimalField("الصافي", max_digits=14, decimal_places=2, default=0)
    notes = models.CharField("ملاحظات", max_length=255, blank=True)

    class Meta:
        verbose_name = "قسيمة راتب"
        verbose_name_plural = "قسائم الرواتب"
        unique_together = ("payroll", "employee")
        ordering = ["employee__number"]

    def __str__(self):
        return f"{self.payroll.number} - {self.employee.name}"

    @property
    def total_deductions(self):
        return self.deductions + self.leave_deduction


class PayslipLine(models.Model):
    payslip = models.ForeignKey(Payslip, on_delete=models.CASCADE, related_name="lines")
    name = models.CharField("البند", max_length=120)
    kind = models.CharField("النوع", max_length=20, choices=SalaryComponent.KIND_CHOICES)
    amount = models.DecimalField("المبلغ", max_digits=14, decimal_places=2, default=0)

    class Meta:
        verbose_name = "بند قسيمة"
        verbose_name_plural = "بنود القسائم"

    def __str__(self):
        return f"{self.payslip.employee.name} - {self.name}"
