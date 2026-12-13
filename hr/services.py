from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.services import audit, next_doc

from .models import (
    Employee,
    LeaveRequest,
    PayrollRun,
    Payslip,
    PayslipLine,
)

MONEY = Decimal("0.01")


def _dec(value):
    return Decimal(str(value or 0))


def money(value):
    return _dec(value).quantize(MONEY, rounding=ROUND_HALF_UP)


def _leave_days_in_period(employee, period_start, period_end):
    days = Decimal("0")
    leaves = LeaveRequest.objects.filter(
        employee=employee,
        status=LeaveRequest.STATUS_APPROVED,
        leave_type__paid=False,
        date_from__lte=period_end,
        date_to__gte=period_start,
    )
    for leave in leaves:
        start = max(leave.date_from, period_start)
        end = min(leave.date_to, period_end)
        if end >= start:
            days += Decimal((end - start).days + 1)
    return days


def _build_payslip(payroll, employee):
    basic = _dec(employee.basic_salary)
    allowances = _dec(employee.total_allowances)
    other_earnings = Decimal("0")
    deductions = _dec(employee.fixed_deduction)
    unpaid_days = _leave_days_in_period(employee, payroll.period_start, payroll.period_end)
    daily_rate = basic / Decimal("30") if basic else Decimal("0")
    leave_deduction = money(daily_rate * unpaid_days)
    if leave_deduction > basic:
        leave_deduction = basic

    payslip = Payslip.objects.create(
        payroll=payroll,
        employee=employee,
        basic_salary=basic,
        allowances=allowances,
        deductions=deductions,
        unpaid_leave_days=unpaid_days,
        leave_deduction=leave_deduction,
    )
    lines = [
        PayslipLine(payslip=payslip, name="الراتب الأساسي", kind="earning", amount=basic),
    ]
    if employee.housing_allowance:
        lines.append(PayslipLine(payslip=payslip, name="بدل السكن", kind="earning", amount=employee.housing_allowance))
    if employee.transport_allowance:
        lines.append(PayslipLine(payslip=payslip, name="بدل النقل", kind="earning", amount=employee.transport_allowance))
    if employee.other_allowance:
        lines.append(PayslipLine(payslip=payslip, name="بدلات أخرى", kind="earning", amount=employee.other_allowance))
    for item in employee.salary_items.select_related("component"):
        if item.component.kind == "earning":
            other_earnings += _dec(item.amount)
            lines.append(PayslipLine(payslip=payslip, name=item.component.name, kind="earning", amount=item.amount))
        else:
            deductions += _dec(item.amount)
            lines.append(PayslipLine(payslip=payslip, name=item.component.name, kind="deduction", amount=item.amount))
    if employee.fixed_deduction:
        lines.append(PayslipLine(payslip=payslip, name="خصومات ثابتة", kind="deduction", amount=employee.fixed_deduction))
    if leave_deduction:
        lines.append(
            PayslipLine(
                payslip=payslip,
                name=f"خصم إجازات غير مدفوعة ({unpaid_days} يوم)",
                kind="deduction",
                amount=leave_deduction,
            )
        )
    PayslipLine.objects.bulk_create(lines)

    gross = money(basic + allowances + other_earnings)
    net = money(gross - deductions - leave_deduction)
    if net < 0:
        net = Decimal("0.00")
    payslip.other_earnings = other_earnings
    payslip.deductions = deductions
    payslip.gross = gross
    payslip.net = net
    payslip.save(update_fields=["other_earnings", "deductions", "gross", "net"])
    return payslip


@transaction.atomic
def create_payroll(period_start, period_end, user, notes=""):
    if period_end < period_start:
        raise ValidationError("نهاية الفترة يجب أن تكون بعد بدايتها.")
    if PayrollRun.objects.filter(
        period_start=period_start, period_end=period_end
    ).exclude(status=PayrollRun.STATUS_CANCELLED).exists():
        raise ValidationError("يوجد مسير رواتب لنفس الفترة مسبقاً.")
    payroll = PayrollRun.objects.create(
        number=next_doc("payroll", "payroll_prefix"),
        period_start=period_start,
        period_end=period_end,
        status=PayrollRun.STATUS_DRAFT,
        notes=notes,
        created_by=user,
    )
    employees = Employee.objects.filter(status__in=[Employee.STATUS_ACTIVE, Employee.STATUS_LEAVE])
    total_gross = Decimal("0")
    total_deductions = Decimal("0")
    total_net = Decimal("0")
    count = 0
    for employee in employees:
        payslip = _build_payslip(payroll, employee)
        total_gross += payslip.gross
        total_deductions += payslip.total_deductions
        total_net += payslip.net
        count += 1
    if count == 0:
        payroll.status = PayrollRun.STATUS_CANCELLED
        payroll.save(update_fields=["status"])
        raise ValidationError("لا يوجد موظفون نشطون لتوليد مسير الرواتب.")
    payroll.employees_count = count
    payroll.total_gross = money(total_gross)
    payroll.total_deductions = money(total_deductions)
    payroll.total_net = money(total_net)
    payroll.save(update_fields=["employees_count", "total_gross", "total_deductions", "total_net"])
    audit(user, "توليد مسير رواتب", payroll, f"رواتب {payroll.period_start} إلى {payroll.period_end}")
    return payroll


def _require_status(payroll, statuses):
    if payroll.status not in statuses:
        raise ValidationError("حالة المسير لا تسمح بهذا الإجراء.")


@transaction.atomic
def submit_payroll_for_review(payroll, user):
    _require_status(payroll, [PayrollRun.STATUS_DRAFT])
    payroll.status = PayrollRun.STATUS_REVIEW
    payroll.save(update_fields=["status"])
    audit(user, "إرسال مسير رواتب للمراجعة", payroll)
    return payroll


@transaction.atomic
def approve_payroll(payroll, user):
    _require_status(payroll, [PayrollRun.STATUS_REVIEW])
    if payroll.created_by_id == user.pk and not user.is_superuser:
        raise ValidationError("لا يمكن لمُنشئ المسير اعتماده بنفسه (HR-04).")
    payroll.status = PayrollRun.STATUS_APPROVED
    payroll.approved_by = user
    payroll.approved_at = timezone.now()
    payroll.save(update_fields=["status", "approved_by", "approved_at"])
    audit(user, "اعتماد مسير رواتب", payroll)
    return payroll


@transaction.atomic
def post_payroll(payroll, user):
    _require_status(payroll, [PayrollRun.STATUS_APPROVED])
    from accounting.services import (
        SALARY_EXPENSE_ACCOUNT,
        SALARY_PAYABLE_ACCOUNT,
        post_entry,
    )

    lines = [
        {
            "account": SALARY_EXPENSE_ACCOUNT,
            "debit": payroll.total_gross,
            "credit": 0,
            "description": f"رواتب {payroll.number}",
        },
        {
            "account": SALARY_PAYABLE_ACCOUNT,
            "debit": 0,
            "credit": payroll.total_net,
            "description": f"صافي رواتب {payroll.number}",
        },
    ]
    if payroll.total_deductions > 0:
        from accounting.models import Account

        deduction_account = Account.objects.filter(code="2400").first()
        if deduction_account is None:
            deduction_account = Account.objects.filter(account_type="liability").order_by("code").first()
        if deduction_account:
            lines.append(
                {
                    "account": deduction_account,
                    "debit": 0,
                    "credit": payroll.total_deductions,
                    "description": f"استقطاعات رواتب {payroll.number}",
                }
            )
        else:
            # لا يوجد حساب استقطاعات: تُخصم من حساب الرواتب المستحقة
            lines[1]["credit"] = payroll.total_net + payroll.total_deductions
    entry = post_entry(
        date=payroll.period_end,
        description=f"مسير رواتب {payroll.number} ({payroll.period_start} → {payroll.period_end})",
        lines=lines,
        reference_type="payroll",
        reference_id=payroll.pk,
        reference_number=payroll.number,
        user=user,
    )
    payroll.journal_entry = entry
    payroll.status = PayrollRun.STATUS_POSTED
    payroll.posted_at = timezone.now()
    payroll.save(update_fields=["journal_entry", "status", "posted_at"])
    audit(user, "ترحيل مسير رواتب", payroll, f"القيد {entry.number}")
    return payroll


@transaction.atomic
def cancel_payroll(payroll, user):
    _require_status(payroll, [PayrollRun.STATUS_DRAFT, PayrollRun.STATUS_REVIEW])
    payroll.status = PayrollRun.STATUS_CANCELLED
    payroll.save(update_fields=["status"])
    audit(user, "إلغاء مسير رواتب", payroll)
    return payroll


@transaction.atomic
def create_leave_request(*, employee, leave_type, date_from, date_to, reason, user):
    if date_to < date_from:
        raise ValidationError("تاريخ النهاية يجب أن يكون بعد تاريخ البداية.")
    days = (date_to - date_from).days + 1
    overlap = LeaveRequest.objects.filter(
        employee=employee,
        status__in=[LeaveRequest.STATUS_PENDING, LeaveRequest.STATUS_APPROVED],
        date_from__lte=date_to,
        date_to__gte=date_from,
    ).exists()
    if overlap:
        raise ValidationError("يوجد طلب إجازة متداخل لنفس الموظف في هذه الفترة.")
    leave = LeaveRequest.objects.create(
        number=next_doc("leave", prefix="LV-"),
        employee=employee,
        leave_type=leave_type,
        date_from=date_from,
        date_to=date_to,
        days=Decimal(days),
        reason=reason,
        created_by=user,
    )
    audit(user, "طلب إجازة", leave, f"{employee.name}: {date_from} → {date_to}")
    return leave


@transaction.atomic
def decide_leave(leave, user, approve=True):
    if leave.status != LeaveRequest.STATUS_PENDING:
        raise ValidationError("تم البت في هذا الطلب مسبقاً.")
    if approve:
        leave.status = LeaveRequest.STATUS_APPROVED
        leave.approved_by = user
        leave.approved_at = timezone.now()
        leave.employee.status = Employee.STATUS_LEAVE
        leave.employee.save(update_fields=["status"])
    else:
        leave.status = LeaveRequest.STATUS_REJECTED
        leave.approved_by = user
        leave.approved_at = timezone.now()
    leave.save(update_fields=["status", "approved_by", "approved_at"])
    audit(user, "اعتماد إجازة" if approve else "رفض إجازة", leave)
    return leave


def payroll_summary(payroll):
    from django.db.models import Sum

    return payroll.payslips.aggregate(gross=Sum("gross"), net=Sum("net"))
