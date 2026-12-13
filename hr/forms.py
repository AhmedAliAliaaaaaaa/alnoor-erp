from django import forms

from core.forms import StyledModelForm

from .models import Department, Employee, SalaryComponent


class DepartmentForm(StyledModelForm):
    class Meta:
        model = Department
        fields = ["name", "manager", "notes"]


class EmployeeForm(StyledModelForm):
    class Meta:
        model = Employee
        fields = [
            "number",
            "name",
            "national_id",
            "phone",
            "email",
            "department",
            "job_title",
            "hire_date",
            "basic_salary",
            "housing_allowance",
            "transport_allowance",
            "other_allowance",
            "fixed_deduction",
            "bank_account",
            "status",
            "user",
        ]
        widgets = {"hire_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["user"].queryset = self.fields["user"].queryset.filter(is_active=True)


class LeaveRequestForm(forms.Form):
    employee = forms.ModelChoiceField(
        queryset=Employee.objects.filter(status__in=[Employee.STATUS_ACTIVE, Employee.STATUS_LEAVE]),
        label="الموظف",
    )
    leave_type = forms.ModelChoiceField(queryset=None, label="نوع الإجازة")
    date_from = forms.DateField(label="من تاريخ", widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(label="إلى تاريخ", widget=forms.DateInput(attrs={"type": "date"}))
    reason = forms.CharField(label="السبب", required=False, max_length=255)

    def __init__(self, *args, **kwargs):
        from .models import LeaveType

        super().__init__(*args, **kwargs)
        self.fields["leave_type"].queryset = LeaveType.objects.all()
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")


class PayrollForm(forms.Form):
    period_start = forms.DateField(label="بداية الفترة", widget=forms.DateInput(attrs={"type": "date"}))
    period_end = forms.DateField(label="نهاية الفترة", widget=forms.DateInput(attrs={"type": "date"}))
    notes = forms.CharField(label="ملاحظات", required=False, max_length=255)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")


class EmployeeSalaryItemForm(forms.Form):
    component = forms.ModelChoiceField(
        queryset=SalaryComponent.objects.filter(is_active=True), label="البند"
    )
    amount = forms.DecimalField(label="المبلغ", min_value=0, max_digits=14, decimal_places=2)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")
