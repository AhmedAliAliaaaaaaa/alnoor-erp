from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.permissions import perm_required
from core.services import audit

from .forms import DepartmentForm, EmployeeForm, EmployeeSalaryItemForm, LeaveRequestForm, PayrollForm
from .models import Department, Employee, EmployeeSalaryItem, LeaveRequest, LeaveType, PayrollRun, Payslip
from .services import (
    approve_payroll,
    cancel_payroll,
    create_leave_request,
    create_payroll,
    decide_leave,
    post_payroll,
    submit_payroll_for_review,
)


@perm_required("hr", "view")
def employee_list(request):
    qs = Employee.objects.select_related("department")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    department = request.GET.get("department", "")
    if q:
        qs = qs.filter(
            Q(name__icontains=q)
            | Q(number__icontains=q)
            | Q(phone__icontains=q)
            | Q(job_title__icontains=q)
        )
    if status:
        qs = qs.filter(status=status)
    if department:
        qs = qs.filter(department_id=department)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    totals = qs.aggregate(gross=Sum("basic_salary"))
    return render(
        request,
        "hr/employee_list.html",
        {
            "page_obj": page,
            "q": q,
            "status": status,
            "department": department,
            "departments": Department.objects.all(),
            "statuses": Employee.STATUS_CHOICES,
            "total_basic": totals["gross"] or Decimal("0"),
            "active_count": qs.filter(status=Employee.STATUS_ACTIVE).count(),
        },
    )


@perm_required("hr", "create")
def employee_create(request):
    form = EmployeeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        employee = form.save()
        audit(request.user, "إضافة موظف", employee, f"{employee.number} - {employee.name}", request)
        messages.success(request, "تم إضافة الموظف.")
        return redirect("hr:employee_detail", pk=employee.pk)
    return render(request, "hr/employee_form.html", {"form": form, "title": "إضافة موظف"})


@perm_required("hr", "edit")
def employee_edit(request, pk):
    employee = get_object_or_404(Employee, pk=pk)
    form = EmployeeForm(request.POST or None, instance=employee)
    if request.method == "POST" and form.is_valid():
        form.save()
        audit(request.user, "تعديل موظف", employee, employee.name, request)
        messages.success(request, "تم تحديث بيانات الموظف.")
        return redirect("hr:employee_detail", pk=employee.pk)
    return render(
        request,
        "hr/employee_form.html",
        {"form": form, "title": f"تعديل: {employee.name}", "object": employee},
    )


@perm_required("hr", "view")
def employee_detail(request, pk):
    employee = get_object_or_404(Employee.objects.select_related("department"), pk=pk)
    items = employee.salary_items.select_related("component")
    form = EmployeeSalaryItemForm(request.POST or None)
    if request.method == "POST":
        if not request.user.can("hr", "edit"):
            messages.error(request, "لا تملك صلاحية تعديل بنود الراتب.")
            return redirect("hr:employee_detail", pk=employee.pk)
        if form.is_valid():
            EmployeeSalaryItem.objects.update_or_create(
                employee=employee,
                component=form.cleaned_data["component"],
                defaults={"amount": form.cleaned_data["amount"]},
            )
            audit(request.user, "تعديل بند راتب", employee, form.cleaned_data["component"].name, request)
            messages.success(request, "تم حفظ بند الراتب.")
            return redirect("hr:employee_detail", pk=employee.pk)
    payslips = employee.payslips.select_related("payroll").order_by("-payroll__period_start")[:12]
    leaves = employee.leaves.select_related("leave_type")[:12]
    return render(
        request,
        "hr/employee_detail.html",
        {
            "employee": employee,
            "items": items,
            "form": form,
            "payslips": payslips,
            "leaves": leaves,
        },
    )


@perm_required("hr", "view")
def department_list(request):
    departments = Department.objects.all()
    form = DepartmentForm(request.POST or None)
    if request.method == "POST":
        if not request.user.can("hr", "create"):
            messages.error(request, "لا تملك صلاحية إضافة الأقسام.")
            return redirect("hr:department_list")
        if form.is_valid():
            form.save()
            messages.success(request, "تم إضافة القسم.")
            return redirect("hr:department_list")
    rows = []
    for department in departments:
        rows.append(
            {
                "department": department,
                "employees": department.employees.count(),
                "payroll_cost": department.employees.aggregate(total=Sum("basic_salary"))["total"]
                or Decimal("0"),
            }
        )
    return render(
        request,
        "hr/department_list.html",
        {"rows": rows, "form": form},
    )


@perm_required("hr", "view")
def leave_list(request):
    qs = LeaveRequest.objects.select_related("employee", "leave_type")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(employee__name__icontains=q))
    if status:
        qs = qs.filter(status=status)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "hr/leave_list.html",
        {
            "page_obj": page,
            "q": q,
            "status": status,
            "statuses": LeaveRequest.STATUS_CHOICES,
            "pending_count": LeaveRequest.objects.filter(status=LeaveRequest.STATUS_PENDING).count(),
        },
    )


@perm_required("hr", "create")
def leave_create(request):
    form = LeaveRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            leave = create_leave_request(
                employee=form.cleaned_data["employee"],
                leave_type=form.cleaned_data["leave_type"],
                date_from=form.cleaned_data["date_from"],
                date_to=form.cleaned_data["date_to"],
                reason=form.cleaned_data.get("reason", ""),
                user=request.user,
            )
            messages.success(request, f"تم تسجيل طلب الإجازة {leave.number}.")
            return redirect("hr:leave_list")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return render(
        request,
        "hr/leave_form.html",
        {"form": form, "leave_types": LeaveType.objects.all()},
    )


@perm_required("hr", "approve")
def leave_decide(request, pk, decision):
    leave = get_object_or_404(LeaveRequest, pk=pk)
    if request.method == "POST":
        try:
            decide_leave(leave, request.user, approve=decision == "approve")
            messages.success(request, "تم اعتماد الإجازة." if decision == "approve" else "تم رفض الإجازة.")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("hr:leave_list")


@perm_required("hr", "view")
def payroll_list(request):
    qs = PayrollRun.objects.select_related("created_by", "approved_by")
    status = request.GET.get("status", "")
    if status:
        qs = qs.filter(status=status)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(
        request,
        "hr/payroll_list.html",
        {"page_obj": page, "status": status, "statuses": PayrollRun.STATUS_CHOICES},
    )


@perm_required("hr", "create")
def payroll_create(request):
    today = timezone.localdate()
    initial = {
        "period_start": date(today.year, today.month, 1),
        "period_end": today,
    }
    form = PayrollForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            payroll = create_payroll(
                period_start=form.cleaned_data["period_start"],
                period_end=form.cleaned_data["period_end"],
                notes=form.cleaned_data.get("notes", ""),
                user=request.user,
            )
            messages.success(
                request,
                f"تم توليد المسير {payroll.number} لعدد {payroll.employees_count} موظف بصافي {payroll.total_net}.",
            )
            return redirect("hr:payroll_detail", pk=payroll.pk)
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return render(request, "hr/payroll_form.html", {"form": form})


@perm_required("hr", "view")
def payroll_detail(request, pk):
    payroll = get_object_or_404(PayrollRun, pk=pk)
    payslips = payroll.payslips.select_related("employee").order_by("employee__number")
    return render(
        request,
        "hr/payroll_detail.html",
        {"payroll": payroll, "payslips": payslips},
    )


@perm_required("hr", "edit")
def payroll_submit(request, pk):
    payroll = get_object_or_404(PayrollRun, pk=pk)
    if request.method == "POST":
        try:
            submit_payroll_for_review(payroll, request.user)
            messages.info(request, "تم إرسال المسير للمراجعة.")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("hr:payroll_detail", pk=payroll.pk)


@perm_required("hr", "approve")
def payroll_approve(request, pk):
    payroll = get_object_or_404(PayrollRun, pk=pk)
    if request.method == "POST":
        try:
            approve_payroll(payroll, request.user)
            messages.success(request, "تم اعتماد مسير الرواتب.")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("hr:payroll_detail", pk=payroll.pk)


@perm_required("hr", "approve")
def payroll_post(request, pk):
    payroll = get_object_or_404(PayrollRun, pk=pk)
    if request.method == "POST":
        try:
            post_payroll(payroll, request.user)
            messages.success(request, "تم ترحيل قيد الرواتب إلى المحاسبة.")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("hr:payroll_detail", pk=payroll.pk)


@perm_required("hr", "approve")
def payroll_cancel(request, pk):
    payroll = get_object_or_404(PayrollRun, pk=pk)
    if request.method == "POST":
        try:
            cancel_payroll(payroll, request.user)
            messages.info(request, "تم إلغاء مسير الرواتب.")
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("hr:payroll_detail", pk=payroll.pk)


@perm_required("hr", "view")
def payslip_print(request, pk):
    payslip = get_object_or_404(Payslip.objects.select_related("employee", "payroll"), pk=pk)
    return render(request, "hr/payslip_print.html", {"payslip": payslip})
