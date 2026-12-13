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
from purchases.models import SupplierBill
from sales.models import Invoice

from .forms import AccountForm, JournalEntryForm, PaymentForm
from .models import Account, JournalEntry, JournalLine, Payment
from .services import (
    account_balance,
    create_payment,
    income_statement,
    post_entry,
    reverse_entry,
    trial_balance,
)


def _parse_manual_entry_lines(request):
    account_ids = request.POST.getlist("account_id")
    debits = request.POST.getlist("debit")
    credits = request.POST.getlist("credit")
    descriptions = request.POST.getlist("line_description")
    lines = []
    for index, account_id in enumerate(account_ids):
        if not account_id:
            continue
        account = Account.objects.filter(pk=account_id, is_active=True).first()
        if account is None:
            raise ValidationError("حساب غير صالح في أحد البنود.")
        try:
            debit = Decimal(debits[index] or "0")
            credit = Decimal(credits[index] or "0")
        except (ValueError, IndexError):
            raise ValidationError("قيم المدين والدائن غير صحيحة.")
        if debit == 0 and credit == 0:
            continue
        lines.append(
            {
                "account": account,
                "debit": debit,
                "credit": credit,
                "description": (descriptions[index] if index < len(descriptions) else "") or "",
            }
        )
    if not lines:
        raise ValidationError("أضف بنداً واحداً على الأقل للقيد.")
    return lines


@perm_required("accounting", "view")
def account_list(request):
    qs = Account.objects.select_related("parent").all()
    q = request.GET.get("q", "").strip()
    account_type = request.GET.get("type", "")
    if q:
        qs = qs.filter(Q(code__icontains=q) | Q(name__icontains=q))
    if account_type:
        qs = qs.filter(account_type=account_type)
    rows = []
    for account in qs:
        balances = account.lines.aggregate(
            debit=Sum("debit"), credit=Sum("credit")
        )
        debit = balances["debit"] or Decimal("0")
        credit = balances["credit"] or Decimal("0")
        balance = debit - credit
        if account.account_type in (Account.TYPE_LIABILITY, Account.TYPE_EQUITY, Account.TYPE_REVENUE):
            balance = credit - debit
        rows.append({"account": account, "debit": debit, "credit": credit, "balance": balance})
    return render(
        request,
        "accounting/account_list.html",
        {"rows": rows, "q": q, "account_type": account_type, "types": Account.TYPE_CHOICES},
    )


@perm_required("accounting", "create")
def account_create(request):
    form = AccountForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        account = form.save()
        audit(request.user, "إنشاء حساب", account, f"الحساب {account.code}", request)
        messages.success(request, "تم إضافة الحساب.")
        return redirect("accounting:account_list")
    return render(request, "accounting/account_form.html", {"form": form, "title": "إضافة حساب"})


@perm_required("accounting", "edit")
def account_edit(request, pk):
    account = get_object_or_404(Account, pk=pk)
    form = AccountForm(request.POST or None, instance=account)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "تم تحديث الحساب.")
        return redirect("accounting:account_list")
    return render(
        request,
        "accounting/account_form.html",
        {"form": form, "title": f"تعديل الحساب {account.code}", "object": account},
    )


@perm_required("accounting", "view")
def entry_list(request):
    qs = JournalEntry.objects.select_related("created_by")
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    date_from = request.GET.get("from", "")
    date_to = request.GET.get("to", "")
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(description__icontains=q) | Q(reference_number__icontains=q))
    if status:
        qs = qs.filter(status=status)
    if date_from:
        qs = qs.filter(date__gte=date_from)
    if date_to:
        qs = qs.filter(date__lte=date_to)
    page = Paginator(qs, 30).get_page(request.GET.get("page"))
    totals = qs.aggregate(debit=Sum("lines__debit"), credit=Sum("lines__credit"))
    return render(
        request,
        "accounting/entry_list.html",
        {
            "page_obj": page,
            "q": q,
            "status": status,
            "date_from": date_from,
            "date_to": date_to,
            "totals": totals,
        },
    )


@perm_required("accounting", "view")
def entry_detail(request, pk):
    entry = get_object_or_404(JournalEntry.objects.select_related("created_by"), pk=pk)
    return render(request, "accounting/entry_detail.html", {"entry": entry})


@perm_required("accounting", "create")
def entry_create(request):
    form = JournalEntryForm(request.POST or None, initial={"date": timezone.localdate()})
    accounts = Account.objects.filter(is_active=True)
    if request.method == "POST" and form.is_valid():
        try:
            lines = _parse_manual_entry_lines(request)
            entry = post_entry(
                date=form.cleaned_data["date"],
                description=form.cleaned_data["description"],
                lines=lines,
                reference_type="manual",
                reference_number=form.cleaned_data.get("reference_number", ""),
                user=request.user,
            )
            audit(request.user, "ترحيل قيد يدوي", entry, f"القيد {entry.number}", request)
            messages.success(request, f"تم ترحيل القيد {entry.number}.")
            return redirect("accounting:entry_detail", pk=entry.pk)
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return render(
        request,
        "accounting/entry_form.html",
        {"form": form, "accounts": accounts},
    )


@perm_required("accounting", "create")
def entry_reverse(request, pk):
    entry = get_object_or_404(JournalEntry, pk=pk)
    if request.method == "POST":
        try:
            reversal = reverse_entry(entry, request.user)
            audit(request.user, "عكس قيد", entry, f"القيد العكسي {reversal.number}", request)
            messages.success(request, f"تم عكس القيد بإنشاء القيد {reversal.number}.")
            return redirect("accounting:entry_detail", pk=reversal.pk)
        except ValidationError as exc:
            messages.error(request, "؛ ".join(exc.messages))
    return redirect("accounting:entry_detail", pk=entry.pk)


def _open_documents(payment_type, party_id):
    if payment_type == Payment.TYPE_CUSTOMER:
        return list(
            Invoice.objects.filter(
                customer_id=party_id,
                status__in=[Invoice.STATUS_UNPAID, Invoice.STATUS_PARTIAL],
            ).order_by("due_date", "date")
        )
    return list(
        SupplierBill.objects.filter(
            supplier_id=party_id,
            status__in=[SupplierBill.STATUS_UNPAID, SupplierBill.STATUS_PARTIAL],
        ).order_by("due_date", "date")
    )


def _build_allocations(payment_type, party_id, amount):
    remaining = Decimal(amount)
    allocations = []
    for document in _open_documents(payment_type, party_id):
        due = document.amount_due
        if due <= 0:
            continue
        take = min(due, remaining)
        allocations.append(
            {
                "document_type": "invoice" if payment_type == Payment.TYPE_CUSTOMER else "bill",
                "document_id": document.pk,
                "document_number": document.number,
                "amount": take,
            }
        )
        remaining -= take
        if remaining <= 0:
            break
    return allocations


@perm_required("accounting", "view")
def payment_list(request):
    qs = Payment.objects.select_related("account")
    q = request.GET.get("q", "").strip()
    payment_type = request.GET.get("type", "")
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(party_name__icontains=q))
    if payment_type:
        qs = qs.filter(payment_type=payment_type)
    page = Paginator(qs, 30).get_page(request.GET.get("page"))
    return render(
        request,
        "accounting/payment_list.html",
        {"page_obj": page, "q": q, "payment_type": payment_type, "types": Payment.TYPE_CHOICES},
    )


@perm_required("accounting", "create")
def payment_create(request):
    initial = {
        "date": timezone.localdate(),
        "payment_type": request.GET.get("type", Payment.TYPE_CUSTOMER),
        "party": "%s:%s" % (request.GET.get("type", Payment.TYPE_CUSTOMER), request.GET.get("party", "")),
    }
    form = PaymentForm(request.POST or None, initial=initial)
    selected_party = None
    open_documents = []
    if request.method == "POST":
        if form.is_valid():
            try:
                allocations = _build_allocations(
                    form.cleaned_data["payment_type"],
                    form.cleaned_data["party_id"],
                    form.cleaned_data["amount"],
                )
                payment = create_payment(
                    payment_type=form.cleaned_data["payment_type"],
                    party_id=form.cleaned_data["party_id"],
                    party_name=form.cleaned_data["party_name"],
                    date=form.cleaned_data["date"],
                    amount=form.cleaned_data["amount"],
                    method=form.cleaned_data["method"],
                    account=form.cleaned_data["account"],
                    allocations=allocations,
                    notes=form.cleaned_data.get("notes", ""),
                    user=request.user,
                )
                audit(request.user, "تسجيل دفعة", payment, f"الدفعة {payment.number}", request)
                messages.success(
                    request,
                    f"تم تسجيل الدفعة {payment.number} وتوزيعها على {len(allocations)} مستند.",
                )
                return redirect("accounting:payment_list")
            except ValidationError as exc:
                messages.error(request, "؛ ".join(exc.messages))
    else:
        party_raw = request.GET.get("party")
        if party_raw:
            try:
                party_type, party_id = party_raw.split(":")
                open_documents = _open_documents(party_type, party_id)
                selected_party = party_raw
            except ValueError:
                open_documents = []
    if request.method == "POST" and form.is_valid():
        selected_party = form.cleaned_data["party"]
        open_documents = _open_documents(
            form.cleaned_data["payment_type"], form.cleaned_data["party_id"]
        )
    return render(
        request,
        "accounting/payment_form.html",
        {
            "form": form,
            "open_documents": open_documents,
            "selected_party": selected_party,
            "party_query": request.GET.get("party", ""),
        },
    )


@perm_required("accounting", "view")
def payment_detail(request, pk):
    payment = get_object_or_404(Payment.objects.select_related("account"), pk=pk)
    return render(
        request,
        "accounting/payment_detail.html",
        {"payment": payment, "allocations": payment.allocations.all()},
    )


@perm_required("accounting", "view")
def ledger(request):
    accounts = Account.objects.filter(is_active=True)
    account_id = request.GET.get("account", "")
    date_from = request.GET.get("from", "")
    date_to = request.GET.get("to", "")
    account = None
    opening = Decimal("0")
    lines = []
    running = Decimal("0")
    if account_id:
        account = get_object_or_404(Account, pk=account_id)
        base = JournalLine.objects.filter(account=account)
        if date_from:
            totals = base.filter(entry__date__lt=date_from).aggregate(
                debit=Sum("debit"), credit=Sum("credit")
            )
            opening = (totals["debit"] or Decimal("0")) - (totals["credit"] or Decimal("0"))
        lines = base.select_related("entry").order_by("entry__date", "entry__pk")
        if date_from:
            lines = lines.filter(entry__date__gte=date_from)
        if date_to:
            lines = lines.filter(entry__date__lte=date_to)
        running = opening
        rows = []
        for line in lines:
            running += line.debit - line.credit
            rows.append({"line": line, "balance": running})
        lines = rows
    return render(
        request,
        "accounting/ledger.html",
        {
            "accounts": accounts,
            "account": account,
            "lines": lines,
            "opening": opening,
            "running": running,
            "date_from": date_from,
            "date_to": date_to,
        },
    )


@perm_required("accounting", "view")
def trial_balance_view(request):
    as_of = request.GET.get("as_of", "")
    as_of_date = date.fromisoformat(as_of) if as_of else None
    rows, total_debit, total_credit = trial_balance(as_of_date)
    return render(
        request,
        "accounting/trial_balance.html",
        {
            "rows": rows,
            "total_debit": total_debit,
            "total_credit": total_credit,
            "balanced": total_debit == total_credit,
            "as_of": as_of,
        },
    )


@perm_required("accounting", "view")
def income_statement_view(request):
    date_from = request.GET.get("from") or timezone.localdate().replace(month=1, day=1)
    date_to = request.GET.get("to") or timezone.localdate()
    if isinstance(date_from, str):
        date_from = date.fromisoformat(date_from)
    if isinstance(date_to, str):
        date_to = date.fromisoformat(date_to)
    data = income_statement(date_from, date_to)
    return render(
        request,
        "accounting/income_statement.html",
        {"data": data, "date_from": date_from, "date_to": date_to},
    )


def _aging_rows(documents, date_field="due_date"):
    today = timezone.localdate()
    rows = []
    totals = {"current": Decimal("0"), "d30": Decimal("0"), "d60": Decimal("0"), "d90": Decimal("0")}
    for document in documents:
        due = getattr(document, date_field)
        outstanding = document.amount_due
        if outstanding <= 0:
            continue
        days = (today - due).days
        if days <= 0:
            bucket = "current"
        elif days <= 30:
            bucket = "d30"
        elif days <= 60:
            bucket = "d60"
        else:
            bucket = "d90"
        totals[bucket] += outstanding
        rows.append({"document": document, "days": days, "bucket": bucket, "outstanding": outstanding})
    return rows, totals


@perm_required("accounting", "view")
def aging(request):
    invoices = Invoice.objects.filter(
        status__in=[Invoice.STATUS_UNPAID, Invoice.STATUS_PARTIAL]
    ).select_related("customer")
    bills = SupplierBill.objects.filter(
        status__in=[SupplierBill.STATUS_UNPAID, SupplierBill.STATUS_PARTIAL]
    ).select_related("supplier")
    ar_rows, ar_totals = _aging_rows(invoices)
    ap_rows, ap_totals = _aging_rows(bills)
    return render(
        request,
        "accounting/aging.html",
        {
            "ar_rows": ar_rows,
            "ar_totals": ar_totals,
            "ap_rows": ap_rows,
            "ap_totals": ap_totals,
            "ar_total": sum(ar_totals.values(), Decimal("0")),
            "ap_total": sum(ap_totals.values(), Decimal("0")),
        },
    )


@perm_required("accounting", "view")
def balance_sheet(request):
    as_of = request.GET.get("as_of", "")
    as_of_date = date.fromisoformat(as_of) if as_of else timezone.localdate()
    assets = []
    liabilities = []
    equity = []
    for account in Account.objects.filter(is_active=True):
        balance = account_balance(account.code, as_of_date)
        if account.account_type == Account.TYPE_ASSET:
            if balance:
                assets.append({"account": account, "balance": balance})
        elif account.account_type == Account.TYPE_LIABILITY:
            if -balance:
                liabilities.append({"account": account, "balance": -balance})
        elif account.account_type == Account.TYPE_EQUITY:
            if -balance:
                equity.append({"account": account, "balance": -balance})
    periods = income_statement(date(as_of_date.year, 1, 1), as_of_date)
    net_profit = periods["net_profit"]
    total_assets = sum((row["balance"] for row in assets), Decimal("0"))
    total_liabilities = sum((row["balance"] for row in liabilities), Decimal("0"))
    total_equity = sum((row["balance"] for row in equity), Decimal("0")) + net_profit
    return render(
        request,
        "accounting/balance_sheet.html",
        {
            "assets": assets,
            "liabilities": liabilities,
            "equity": equity,
            "net_profit": net_profit,
            "total_assets": total_assets,
            "total_liabilities": total_liabilities,
            "total_equity": total_equity,
            "as_of": as_of_date,
        },
    )
