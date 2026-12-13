import csv
from datetime import date
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from accounting.models import JournalEntry
from accounting.services import account_balance, income_statement
from core.models import AuditLog
from core.permissions import any_perm_required, perm_required
from hr.models import Employee, LeaveRequest, PayrollRun
from inventory.models import Product, StockLevel
from inventory.services import low_stock_products
from production.models import ProductionOrder
from purchases.models import PurchaseOrder, Supplier, SupplierBill
from sales.models import Customer, Invoice, SalesOrder
from sales.services import sales_summary


def _month_start(today):
    return today.replace(day=1)


def _sum(queryset, field):
    return queryset.aggregate(total=Sum(field))["total"] or Decimal("0")


@login_required
def dashboard(request):
    today = timezone.localdate()
    month_start = _month_start(today)
    context = {
        "today": today,
        "month_start": month_start,
        "is_sales": request.user.can("sales", "view"),
        "is_purchases": request.user.can("purchases", "view"),
        "is_inventory": request.user.can("inventory", "view"),
        "is_accounting": request.user.can("accounting", "view"),
        "is_hr": request.user.can("hr", "view"),
        "is_production": request.user.can("production", "view"),
    }

    if context["is_sales"]:
        invoices = Invoice.objects.exclude(status=Invoice.STATUS_VOID)
        context["sales_month"] = _sum(invoices.filter(date__gte=month_start), "total")
        context["sales_today"] = _sum(invoices.filter(date=today), "total")
        context["ar_total"] = _sum(invoices.filter(status__in=[Invoice.STATUS_UNPAID, Invoice.STATUS_PARTIAL]), "total") - _sum(
            invoices.filter(status__in=[Invoice.STATUS_UNPAID, Invoice.STATUS_PARTIAL]), "paid_amount"
        )
        context["overdue_invoices"] = invoices.filter(
            status__in=[Invoice.STATUS_UNPAID, Invoice.STATUS_PARTIAL], due_date__lt=today
        ).count()
        context["open_orders"] = SalesOrder.objects.filter(
            status__in=[SalesOrder.STATUS_CONFIRMED, SalesOrder.STATUS_PARTIAL]
        ).count()
        context["recent_invoices"] = invoices.select_related("customer").order_by("-date", "-pk")[:6]
        context["top_customers"] = (
            invoices.filter(date__gte=month_start)
            .values("customer__name")
            .annotate(total=Sum("total"))
            .order_by("-total")[:5]
        )

    if context["is_purchases"]:
        bills = SupplierBill.objects.exclude(status=SupplierBill.STATUS_VOID)
        context["ap_total"] = _sum(bills.filter(status__in=[SupplierBill.STATUS_UNPAID, SupplierBill.STATUS_PARTIAL]), "total") - _sum(
            bills.filter(status__in=[SupplierBill.STATUS_UNPAID, SupplierBill.STATUS_PARTIAL]), "paid_amount"
        )
        context["pending_pos"] = PurchaseOrder.objects.filter(status=PurchaseOrder.STATUS_PENDING).count()
        context["open_pos"] = PurchaseOrder.objects.filter(
            status__in=[
                PurchaseOrder.STATUS_APPROVED,
                PurchaseOrder.STATUS_SENT,
                PurchaseOrder.STATUS_PARTIAL,
            ]
        ).count()
        context["recent_bills"] = bills.select_related("supplier").order_by("-date", "-pk")[:6]

    low_stock = low_stock_products()
    if context["is_inventory"]:
        stock_rows = (
            StockLevel.objects.select_related("product")
            .values("product__cost_price")
            .annotate(quantity=Sum("quantity"))
        )
        context["stock_value"] = sum(
            (row["quantity"] * row["product__cost_price"] for row in stock_rows), Decimal("0")
        )
        context["low_stock_count"] = len(low_stock)
        context["low_stock_rows"] = low_stock[:8]

    if context["is_accounting"]:
        context["cash_balance"] = account_balance("1100") + account_balance("1110")
        ytd = income_statement(date(today.year, 1, 1), today)
        context["revenue_ytd"] = ytd["total_revenue"]
        context["expense_ytd"] = ytd["total_expense"]
        context["net_profit_ytd"] = ytd["net_profit"]
        context["recent_entries"] = JournalEntry.objects.select_related("created_by").filter(
            status=JournalEntry.STATUS_POSTED
        )[:6]

    if context["is_hr"]:
        context["employees_count"] = Employee.objects.exclude(status=Employee.STATUS_TERMINATED).count()
        context["pending_leaves"] = LeaveRequest.objects.filter(status=LeaveRequest.STATUS_PENDING).count()
        context["last_payroll"] = PayrollRun.objects.order_by("-period_start", "-pk").first()

    if context["is_production"]:
        context["production_open"] = ProductionOrder.objects.filter(
            status__in=[ProductionOrder.STATUS_PLANNED, ProductionOrder.STATUS_IN_PROGRESS]
        ).count()
        context["production_orders"] = ProductionOrder.objects.select_related("product").filter(
            status__in=[ProductionOrder.STATUS_PLANNED, ProductionOrder.STATUS_IN_PROGRESS]
        )[:6]

    if request.user.can("core", "view"):
        context["recent_activity"] = AuditLog.objects.select_related("user")[:8]

    return render(request, "reports/dashboard.html", context)


@perm_required("reports", "view")
def hub(request):
    today = timezone.localdate()
    month_start = _month_start(today)
    stats = {
        "invoices": Invoice.objects.exclude(status=Invoice.STATUS_VOID).count(),
        "customers": Customer.objects.filter(is_active=True).count(),
        "suppliers": Supplier.objects.filter(is_active=True).count(),
        "products": Product.objects.filter(is_active=True).count(),
        "employees": Employee.objects.exclude(status=Employee.STATUS_TERMINATED).count(),
        "journal_entries": JournalEntry.objects.filter(status=JournalEntry.STATUS_POSTED).count(),
        "sales_month": _sum(Invoice.objects.exclude(status=Invoice.STATUS_VOID).filter(date__gte=month_start), "total"),
        "purchases_month": _sum(SupplierBill.objects.exclude(status=SupplierBill.STATUS_VOID).filter(date__gte=month_start), "total"),
    }
    return render(request, "reports/hub.html", {"stats": stats, "today": today})


def _report_dates(request):
    today = timezone.localdate()
    date_from = request.GET.get("from") or date(today.year, 1, 1).isoformat()
    date_to = request.GET.get("to") or today.isoformat()
    try:
        date_from = date.fromisoformat(date_from)
        date_to = date.fromisoformat(date_to)
    except ValueError:
        date_from = date(today.year, 1, 1)
        date_to = today
    return date_from, date_to


def _csv_response(filename, header, rows):
    response = HttpResponse(content_type="text/csv; charset=utf-8-sig")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(header)
    for row in rows:
        writer.writerow(row)
    return response


@any_perm_required(("reports", "view"), ("sales", "view"))
def sales_report(request):
    date_from, date_to = _report_dates(request)
    data = sales_summary(date_from, date_to)
    if request.GET.get("export") == "csv":
        rows = []
        for invoice in data["invoices"].select_related("customer"):
            rows.append(
                [
                    invoice.number,
                    invoice.date,
                    invoice.customer.name,
                    invoice.subtotal,
                    invoice.tax,
                    invoice.total,
                    invoice.paid_amount,
                    invoice.get_status_display(),
                ]
            )
        return _csv_response(
            "sales-report.csv",
            ["الفاتورة", "التاريخ", "العميل", "قبل الضريبة", "الضريبة", "الإجمالي", "المدفوع", "الحالة"],
            rows,
        )
    return render(
        request,
        "reports/sales_report.html",
        {"data": data, "date_from": date_from, "date_to": date_to},
    )


def _purchases_data(date_from, date_to):
    bills = SupplierBill.objects.exclude(status=SupplierBill.STATUS_VOID).filter(
        date__gte=date_from, date__lte=date_to
    )
    totals = bills.aggregate(subtotal=Sum("subtotal"), tax=Sum("tax"), total=Sum("total"))
    by_supplier = bills.values("supplier__name").annotate(total=Sum("total")).order_by("-total")
    orders = PurchaseOrder.objects.filter(date__gte=date_from, date__lte=date_to)
    return {
        "count": bills.count(),
        "subtotal": totals["subtotal"] or Decimal("0"),
        "tax": totals["tax"] or Decimal("0"),
        "total": totals["total"] or Decimal("0"),
        "by_supplier": by_supplier,
        "bills": bills.select_related("supplier"),
        "orders_count": orders.count(),
        "orders_total": _sum(orders, "total"),
    }


@any_perm_required(("reports", "view"), ("purchases", "view"))
def purchases_report(request):
    date_from, date_to = _report_dates(request)
    data = _purchases_data(date_from, date_to)
    if request.GET.get("export") == "csv":
        rows = [
            [bill.number, bill.date, bill.supplier.name, bill.subtotal, bill.tax, bill.total, bill.paid_amount]
            for bill in data["bills"]
        ]
        return _csv_response(
            "purchases-report.csv",
            ["الفاتورة", "التاريخ", "المورد", "قبل الضريبة", "الضريبة", "الإجمالي", "المدفوع"],
            rows,
        )
    return render(
        request,
        "reports/purchases_report.html",
        {"data": data, "date_from": date_from, "date_to": date_to},
    )


def _stock_data():
    rows = []
    total_quantity = Decimal("0")
    total_value = Decimal("0")
    products = Product.objects.filter(is_active=True).select_related("category").annotate(
        stock=Sum("stock_levels__quantity")
    )
    for product in products:
        quantity = product.stock or Decimal("0")
        value = quantity * product.cost_price
        total_quantity += quantity
        total_value += value
        rows.append(
            {
                "product": product,
                "quantity": quantity,
                "value": value,
                "low": (not product.is_service) and quantity < product.reorder_level,
            }
        )
    rows.sort(key=lambda row: row["product"].name)
    return rows, total_quantity, total_value


@any_perm_required(("reports", "view"), ("inventory", "view"))
def stock_report(request):
    rows, total_quantity, total_value = _stock_data()
    if request.GET.get("export") == "csv":
        csv_rows = [
            [
                row["product"].sku,
                row["product"].name,
                row["product"].category.name if row["product"].category else "",
                row["quantity"],
                row["product"].cost_price,
                row["product"].sale_price,
                row["value"],
            ]
            for row in rows
        ]
        return _csv_response(
            "stock-report.csv",
            ["الرمز", "المنتج", "الفئة", "الكمية", "التكلفة", "سعر البيع", "قيمة المخزون"],
            csv_rows,
        )
    return render(
        request,
        "reports/stock_report.html",
        {"rows": rows, "total_quantity": total_quantity, "total_value": total_value},
    )
