from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from core.services import next_doc

from .models import Account, JournalEntry, JournalLine, Payment, PaymentAllocation

AR_ACCOUNT = "1200"
AP_ACCOUNT = "2100"
CASH_ACCOUNT = "1100"
BANK_ACCOUNT = "1110"
INVENTORY_ACCOUNT = "1300"
VAT_INPUT_ACCOUNT = "1400"
VAT_OUTPUT_ACCOUNT = "2200"
SALES_REVENUE_ACCOUNT = "4100"
COGS_ACCOUNT = "5100"
SALARY_EXPENSE_ACCOUNT = "5300"
SALARY_PAYABLE_ACCOUNT = "2300"


def _dec(value):
    try:
        return Decimal(str(value or 0))
    except (InvalidOperation, ValueError):
        raise ValidationError("قيمة رقمية غير صحيحة.")


def get_account(code):
    try:
        return Account.objects.get(code=code)
    except Account.DoesNotExist:
        raise ValidationError(f"الحساب {code} غير موجود في دليل الحسابات.")


@transaction.atomic
def post_entry(
    *,
    date,
    description,
    lines,
    reference_type="",
    reference_id="",
    reference_number="",
    user=None,
):
    """دالة ترحيل القيد الموحدة التي تستدعيها كل الوحدات (ACC-03)."""
    normalized = []
    total_debit = Decimal("0.00")
    total_credit = Decimal("0.00")
    for line in lines:
        account = line.get("account")
        if isinstance(account, str):
            account = get_account(account)
        if account is None:
            raise ValidationError("كل بند قيد يحتاج حساباً.")
        debit = _dec(line.get("debit"))
        credit = _dec(line.get("credit"))
        if debit < 0 or credit < 0:
            raise ValidationError("لا يمكن أن يكون المدين أو الدائن سالباً.")
        if debit and credit:
            raise ValidationError("لا يمكن أن يكون البند مديناً ودائناً في نفس الوقت.")
        if debit == 0 and credit == 0:
            raise ValidationError("لا يمكن حفظ بند بقيمة صفر.")
        total_debit += debit
        total_credit += credit
        normalized.append(
            {
                "account": account,
                "debit": debit,
                "credit": credit,
                "description": line.get("description", description),
            }
        )
    if total_debit != total_credit:
        raise ValidationError(
            f"القيد غير متوازن: المدين {total_debit} والدائن {total_credit}. لا يُحفظ القيد غير المتوازن."
        )
    if total_debit == 0:
        raise ValidationError("لا يمكن ترحيل قيد بقيمة صفر.")

    entry = JournalEntry.objects.create(
        number=next_doc("journal", "journal_prefix"),
        date=date,
        description=description,
        reference_type=reference_type,
        reference_id=str(reference_id or ""),
        reference_number=reference_number or "",
        created_by=user,
    )
    JournalLine.objects.bulk_create(
        [
            JournalLine(
                entry=entry,
                account=line["account"],
                debit=line["debit"],
                credit=line["credit"],
                description=line["description"],
            )
            for line in normalized
        ]
    )
    return entry


@transaction.atomic
def reverse_entry(entry, user=None):
    if entry.status == JournalEntry.STATUS_VOID:
        raise ValidationError("هذا القيد معكوس مسبقاً.")
    lines = [
        {
            "account": line.account,
            "debit": line.credit,
            "credit": line.debit,
            "description": f"عكس: {line.description}",
        }
        for line in entry.lines.select_related("account")
    ]
    reversal = post_entry(
        date=entry.date,
        description=f"قيد عكسي للقيد {entry.number}",
        lines=lines,
        reference_type="reversal",
        reference_id=entry.pk,
        reference_number=entry.number,
        user=user,
    )
    entry.status = JournalEntry.STATUS_VOID
    entry.reversal_entry = reversal
    entry.save(update_fields=["status", "reversal_entry"])
    return reversal


def account_balance(code, as_of=None):
    # تشمل القيود الملغاة والقيود العكسية معاً حتى يتصفّر الأثر المحاسبي بعد العكس
    qs = JournalLine.objects.filter(account__code=code)
    if as_of:
        qs = qs.filter(entry__date__lte=as_of)
    totals = qs.aggregate(debit=Sum("debit"), credit=Sum("credit"))
    return (totals["debit"] or Decimal("0")) - (totals["credit"] or Decimal("0"))


def trial_balance(as_of=None):
    lines = JournalLine.objects.all()
    if as_of:
        lines = lines.filter(entry__date__lte=as_of)
    rows = (
        lines.values("account__code", "account__name", "account__account_type")
        .annotate(debit=Sum("debit"), credit=Sum("credit"))
        .order_by("account__code")
    )
    result = []
    total_debit = Decimal("0")
    total_credit = Decimal("0")
    for row in rows:
        debit = row["debit"] or Decimal("0")
        credit = row["credit"] or Decimal("0")
        balance = debit - credit
        if row["account__account_type"] in (Account.TYPE_LIABILITY, Account.TYPE_EQUITY, Account.TYPE_REVENUE):
            balance = credit - debit
        total_debit += debit
        total_credit += credit
        result.append(
            {
                "code": row["account__code"],
                "name": row["account__name"],
                "type": row["account__account_type"],
                "debit": debit,
                "credit": credit,
                "balance": balance,
            }
        )
    return result, total_debit, total_credit


def income_statement(date_from, date_to):
    lines = JournalLine.objects.filter(
        entry__date__gte=date_from,
        entry__date__lte=date_to,
        account__account_type__in=[Account.TYPE_REVENUE, Account.TYPE_EXPENSE],
    )
    rows = (
        lines.values("account__code", "account__name", "account__account_type")
        .annotate(debit=Sum("debit"), credit=Sum("credit"))
        .order_by("account__code")
    )
    revenue = []
    expenses = []
    total_revenue = Decimal("0")
    total_expense = Decimal("0")
    for row in rows:
        debit = row["debit"] or Decimal("0")
        credit = row["credit"] or Decimal("0")
        if row["account__account_type"] == Account.TYPE_REVENUE:
            amount = credit - debit
            total_revenue += amount
            revenue.append({"name": row["account__name"], "code": row["account__code"], "amount": amount})
        else:
            amount = debit - credit
            total_expense += amount
            expenses.append({"name": row["account__name"], "code": row["account__code"], "amount": amount})
    return {
        "revenue": revenue,
        "expenses": expenses,
        "total_revenue": total_revenue,
        "total_expense": total_expense,
        "net_profit": total_revenue - total_expense,
    }


@transaction.atomic
def create_payment(
    *,
    payment_type,
    party_id,
    party_name,
    date,
    amount,
    method,
    account,
    allocations,
    notes="",
    user=None,
):
    amount = _dec(amount)
    if amount <= 0:
        raise ValidationError("مبلغ الدفعة يجب أن يكون أكبر من صفر.")
    allocation_total = sum((_dec(a["amount"]) for a in allocations), Decimal("0"))
    if allocation_total > amount:
        raise ValidationError("مجموع التوزيعات أكبر من مبلغ الدفعة.")
    for allocation in allocations:
        if _dec(allocation["amount"]) <= 0:
            raise ValidationError("مبلغ التوزيع يجب أن يكون أكبر من صفر.")

    counter_account = AR_ACCOUNT if payment_type == Payment.TYPE_CUSTOMER else AP_ACCOUNT
    entry = post_entry(
        date=date,
        description=f"{'تحصيل' if payment_type == Payment.TYPE_CUSTOMER else 'دفعة'} - {party_name}",
        lines=[
            {"account": account, "debit": amount, "credit": 0, "description": "دفعة"},
            {"account": counter_account, "debit": 0, "credit": amount, "description": "دفعة"},
        ],
        reference_type="payment",
        user=user,
    )
    payment = Payment.objects.create(
        number=next_doc("payment", "payment_prefix"),
        payment_type=payment_type,
        party_id=party_id,
        party_name=party_name,
        date=date,
        amount=amount,
        method=method,
        account=account,
        notes=notes,
        journal_entry=entry,
        created_by=user,
    )
    entry.reference_id = payment.pk
    entry.reference_number = payment.number
    entry.save(update_fields=["reference_id", "reference_number"])

    for allocation in allocations:
        alloc = PaymentAllocation.objects.create(
            payment=payment,
            document_type=allocation["document_type"],
            document_id=allocation["document_id"],
            document_number=allocation["document_number"],
            amount=_dec(allocation["amount"]),
        )
        if alloc.document_type == PaymentAllocation.DOC_INVOICE:
            from sales.services import apply_invoice_payment

            apply_invoice_payment(alloc.document_id, alloc.amount)
        else:
            from purchases.services import apply_bill_payment

            apply_bill_payment(alloc.document_id, alloc.amount)
    return payment
