"""اختبارات تكاملية للنواة والوحدات: الصلاحيات، التسلسل، القيود، ودورات العمل."""

from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from accounting.models import Account, JournalEntry, Payment, PaymentAllocation
from accounting.services import account_balance, create_payment, post_entry, reverse_entry, trial_balance
from core.models import CompanySettings, Role, User
from core.services import next_doc
from hr.models import Department, Employee, PayrollRun
from hr.services import approve_payroll, create_payroll, post_payroll, submit_payroll_for_review
from inventory.models import Category, Product, StockLevel, Warehouse
from inventory.services import receive_stock
from production.models import ProductionOrder
from production.services import complete_production, create_bom, create_production_order, start_production
from purchases.models import PurchaseOrder, Supplier
from purchases.services import (
    approve_purchase_order,
    create_purchase_order,
    create_supplier_bill,
    receive_goods,
    submit_purchase_order,
)
from sales.models import Customer, Invoice
from sales.services import (
    confirm_order,
    convert_quote_to_order,
    create_quote,
    deliver_order,
    invoice_order,
)

D = Decimal


class ERPTestBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()

        cls.manager_role = Role.objects.create(name="مدير", slug="manager")
        cls.manager_role.set_permissions({f"{m}.{a}" for m in [
            "core", "inventory", "sales", "purchases", "accounting", "hr", "production", "reports"
        ] for a in ["view", "create", "edit", "approve", "delete"]})

        cls.clerk_role = Role.objects.create(name="موظف", slug="clerk")
        cls.clerk_role.set_permissions({f"{m}.{a}" for m in [
            "sales", "purchases", "inventory", "hr", "production"
        ] for a in ["view", "create", "edit"]} | {"accounting.view", "reports.view"})

        cls.store_role = Role.objects.create(name="مستودع", slug="store")
        cls.store_role.set_permissions({"inventory.view", "inventory.edit", "sales.view", "production.view"})

        cls.manager = User.objects.create_user(username="manager", password="123456", first_name="مدير")
        cls.manager.role = cls.manager_role
        cls.manager.save()

        cls.clerk = User.objects.create_user(username="clerk", password="123456", first_name="موظف")
        cls.clerk.role = cls.clerk_role
        cls.clerk.save()

        cls.store_user = User.objects.create_user(username="store", password="123456")
        cls.store_user.role = cls.store_role
        cls.store_user.save()

        company = CompanySettings.get()
        company.po_approval_threshold = D("5000.00")
        company.tax_rate = D("15.00")
        company.save()

        account_data = [
            ("1100", "الصندوق", Account.TYPE_ASSET),
            ("1110", "البنك", Account.TYPE_ASSET),
            ("1200", "العملاء", Account.TYPE_ASSET),
            ("1300", "المخزون", Account.TYPE_ASSET),
            ("1400", "ضريبة مدخلات", Account.TYPE_ASSET),
            ("2100", "الموردون", Account.TYPE_LIABILITY),
            ("2200", "ضريبة مخرجات", Account.TYPE_LIABILITY),
            ("2300", "رواتب مستحقة", Account.TYPE_LIABILITY),
            ("2400", "استقطاعات", Account.TYPE_LIABILITY),
            ("3100", "رأس المال", Account.TYPE_EQUITY),
            ("4100", "إيرادات المبيعات", Account.TYPE_REVENUE),
            ("5100", "تكلفة البضاعة المباعة", Account.TYPE_EXPENSE),
            ("5200", "تسويات المخزون", Account.TYPE_EXPENSE),
            ("5300", "مصروف الرواتب", Account.TYPE_EXPENSE),
        ]
        cls.accounts = {}
        for code, name, account_type in account_data:
            cls.accounts[code] = Account.objects.create(code=code, name=name, account_type=account_type)

        cls.warehouse = Warehouse.objects.create(name="المستودع الرئيسي", code="WH-01")
        cls.warehouse2 = Warehouse.objects.create(name="مستودع الفرع", code="WH-02")
        cls.category = Category.objects.create(name="إلكترونيات")
        cls.materials = Category.objects.create(name="مواد خام")
        cls.product = Product.objects.create(
            sku="P-001", name="منتج نهائي", category=cls.category,
            cost_price=D("100.00"), sale_price=D("150.00"), reorder_level=D("2.00"),
        )
        cls.component = Product.objects.create(
            sku="C-001", name="مكوّن", category=cls.materials,
            cost_price=D("10.00"), sale_price=D("0.00"),
        )
        receive_stock(
            product=cls.product, warehouse=cls.warehouse, quantity=D("10"),
            unit_cost=D("100.00"), reason="رصيد اختباري", user=cls.clerk,
        )
        receive_stock(
            product=cls.component, warehouse=cls.warehouse, quantity=D("50"),
            unit_cost=D("10.00"), reason="رصيد اختباري", user=cls.clerk,
        )

        cls.customer = Customer.objects.create(name="عميل اختباري", payment_terms_days=30, credit_limit=D("0"))
        cls.supplier = Supplier.objects.create(name="مورد اختباري", payment_terms_days=30)

        cls.department = Department.objects.create(name="الإدارة")
        cls.employee = Employee.objects.create(
            number="EMP-001", name="موظف اختباري", department=cls.department,
            job_title="أخصائي", hire_date=cls.today - timedelta(days=365),
            basic_salary=D("1000.00"), housing_allowance=D("200.00"),
            transport_allowance=D("0.00"), other_allowance=D("0.00"),
        )


class DocumentSequenceTests(ERPTestBase):
    def test_numbers_are_sequential_without_gaps(self):
        first = next_doc("test_doc", prefix="TST-")
        second = next_doc("test_doc", prefix="TST-")
        third = next_doc("test_doc", prefix="TST-")
        self.assertEqual([first, second, third], ["TST-00001", "TST-00002", "TST-00003"])

    def test_sequence_is_per_document_type(self):
        next_doc("type_a", prefix="A-")
        next_doc("type_a", prefix="A-")
        self.assertTrue(next_doc("type_b", prefix="B-").startswith("B-00001"))


class JournalTests(ERPTestBase):
    def test_unbalanced_entry_is_rejected_and_not_saved(self):
        with self.assertRaises(ValidationError):
            post_entry(
                date=self.today,
                description="قيد غير متوازن اختبار",
                lines=[
                    {"account": self.accounts["1100"], "debit": D("100"), "credit": D("0")},
                    {"account": self.accounts["3100"], "debit": D("0"), "credit": D("90")},
                ],
                user=self.clerk,
            )
        self.assertFalse(JournalEntry.objects.filter(description="قيد غير متوازن اختبار").exists())

    def test_posting_then_reversal_restores_balance(self):
        entry = post_entry(
            date=self.today,
            description="إيداع رأس مال",
            lines=[
                {"account": "1100", "debit": D("500.00"), "credit": D("0")},
                {"account": "3100", "debit": D("0"), "credit": D("500.00")},
            ],
            user=self.clerk,
        )
        self.assertEqual(account_balance("1100"), D("500.00"))
        reverse_entry(entry, self.manager)
        entry.refresh_from_db()
        self.assertEqual(entry.status, JournalEntry.STATUS_VOID)
        self.assertEqual(account_balance("1100"), D("0.00"))

    def test_trial_balance_is_always_balanced(self):
        post_entry(
            date=self.today,
            description="قيد توازن",
            lines=[
                {"account": "1100", "debit": D("300.00"), "credit": D("0")},
                {"account": "4100", "debit": D("0"), "credit": D("300.00")},
            ],
            user=self.clerk,
        )
        _, debit, credit = trial_balance()
        self.assertEqual(debit, credit)


class SalesCycleTests(ERPTestBase):
    def _build_invoice(self):
        quote = create_quote(
            customer=self.customer,
            date=self.today,
            valid_until=self.today + timedelta(days=30),
            notes="عرض اختباري",
            lines=[{"product": self.product, "quantity": D("2"), "unit_price": D("150.00"), "tax_rate": D("15")}],
            user=self.clerk,
        )
        order = convert_quote_to_order(quote, self.clerk)
        confirm_order(order, self.clerk)
        deliver_order(order, self.warehouse, {order.lines.first().pk: D("2")}, self.store_user, date=self.today)
        return invoice_order(order, self.clerk, date=self.today)

    def test_full_cycle_updates_stock_and_creates_balanced_invoice(self):
        invoice = self._build_invoice()
        self.assertEqual(invoice.subtotal, D("300.00"))
        self.assertEqual(invoice.tax, D("45.00"))
        self.assertEqual(invoice.total, D("345.00"))
        self.assertEqual(self.product.stock_total, D("8.00"))
        self.assertEqual(account_balance("1200"), D("345.00"))
        self.assertEqual(account_balance("2200"), D("-45.00"))
        entry = invoice.journal_entry
        self.assertTrue(entry.lines.exists())

    def test_partial_payment_updates_invoice_status(self):
        invoice = self._build_invoice()
        create_payment(
            payment_type=Payment.TYPE_CUSTOMER,
            party_id=self.customer.pk,
            party_name=self.customer.name,
            date=self.today,
            amount=D("100.00"),
            method=Payment.METHOD_BANK,
            account=self.accounts["1110"],
            allocations=[{
                "document_type": PaymentAllocation.DOC_INVOICE,
                "document_id": invoice.pk,
                "document_number": invoice.number,
                "amount": D("100.00"),
            }],
            user=self.clerk,
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.paid_amount, D("100.00"))
        self.assertEqual(invoice.status, Invoice.STATUS_PARTIAL)
        self.assertEqual(invoice.amount_due, D("245.00"))

    def test_cannot_confirm_order_beyond_available_stock(self):
        quote = create_quote(
            customer=self.customer, date=self.today, valid_until=self.today + timedelta(days=10),
            notes="كمية كبيرة",
            lines=[{"product": self.product, "quantity": D("50"), "unit_price": D("150.00"), "tax_rate": D("15")}],
            user=self.clerk,
        )
        order = convert_quote_to_order(quote, self.clerk)
        with self.assertRaises(ValidationError):
            confirm_order(order, self.clerk)


class PurchaseCycleTests(ERPTestBase):
    def _lines(self, quantity, price):
        return [{"product": self.product, "quantity": D(quantity), "unit_price": D(price), "tax_rate": D("15")}]

    def test_below_threshold_is_auto_approved(self):
        order = create_purchase_order(
            supplier=self.supplier, date=self.today, notes="", lines=self._lines("2", "100.00"), user=self.clerk,
        )
        submit_purchase_order(order, self.clerk)
        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.STATUS_APPROVED)

    def test_above_threshold_requires_independent_approval(self):
        order = create_purchase_order(
            supplier=self.supplier, date=self.today, notes="", lines=self._lines("10", "1000.00"), user=self.clerk,
        )
        submit_purchase_order(order, self.clerk)
        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.STATUS_PENDING)
        with self.assertRaises(ValidationError):
            approve_purchase_order(order, self.clerk)
        approve_purchase_order(order, self.manager)
        order.refresh_from_db()
        self.assertEqual(order.status, PurchaseOrder.STATUS_APPROVED)

    def test_receipt_and_bill_increase_stock_and_payables(self):
        order = create_purchase_order(
            supplier=self.supplier, date=self.today, notes="", lines=self._lines("5", "50.00"), user=self.clerk,
        )
        submit_purchase_order(order, self.clerk)
        order.refresh_from_db()
        receive_goods(
            order=order, warehouse=self.warehouse,
            quantities={order.lines.first().pk: D("5")}, user=self.clerk, date=self.today,
        )
        bill = create_supplier_bill(order, self.clerk, date=self.today)
        self.assertEqual(bill.total, D("287.50"))
        self.assertEqual(account_balance("2100"), D("-287.50"))
        self.assertEqual(StockLevel.objects.get(product=self.product, warehouse=self.warehouse).quantity, D("15.00"))


class PayrollTests(ERPTestBase):
    def _payroll(self):
        period_end = self.today.replace(day=1) - timedelta(days=1)
        period_start = period_end.replace(day=1)
        return create_payroll(period_start=period_start, period_end=period_end, user=self.clerk)

    def test_creator_cannot_approve_payroll(self):
        payroll = self._payroll()
        submit_payroll_for_review(payroll, self.clerk)
        with self.assertRaises(ValidationError):
            approve_payroll(payroll, self.clerk)

    def test_payroll_cycle_posts_salary_entry(self):
        payroll = self._payroll()
        self.assertEqual(payroll.employees_count, 1)
        self.assertEqual(payroll.total_net, D("1200.00"))
        submit_payroll_for_review(payroll, self.clerk)
        approve_payroll(payroll, self.manager)
        post_payroll(payroll, self.manager)
        payroll.refresh_from_db()
        self.assertEqual(payroll.status, PayrollRun.STATUS_POSTED)
        self.assertIsNotNone(payroll.journal_entry)
        self.assertEqual(account_balance("5300"), D("1200.00"))
        self.assertEqual(account_balance("2300"), D("-1200.00"))


class ProductionTests(ERPTestBase):
    def test_production_consumes_components_and_receives_finished_goods(self):
        bom = create_bom(
            product=self.product,
            labor_cost_per_unit=D("5.00"),
            overhead_cost_per_unit=D("2.00"),
            notes="",
            lines=[{"component": self.component, "quantity": D("2")}],
            user=self.clerk,
        )
        order = create_production_order(
            product=self.product, quantity=D("3"), raw_warehouse=self.warehouse,
            finished_warehouse=self.warehouse2, start_date=self.today,
            due_date=self.today + timedelta(days=2), notes="", user=self.clerk,
        )
        self.assertEqual(order.bom, bom)
        start_production(order, self.clerk)
        complete_production(order, self.manager)
        order.refresh_from_db()
        self.assertEqual(order.status, ProductionOrder.STATUS_COMPLETED)
        self.assertEqual(order.material_cost, D("60.00"))
        self.assertEqual(order.total_cost, D("81.00"))
        self.assertEqual(StockLevel.objects.get(product=self.component, warehouse=self.warehouse).quantity, D("44.00"))
        self.assertEqual(StockLevel.objects.get(product=self.product, warehouse=self.warehouse2).quantity, D("3.00"))
        self.assertEqual(account_balance("1300"), D("21.00"))
        self.assertIsNotNone(order.journal_entry)


class PermissionTests(ERPTestBase):
    def setUp(self):
        self.client.force_login(self.store_user)

    def test_allowed_module_is_accessible(self):
        response = self.client.get("/inventory/products/")
        self.assertEqual(response.status_code, 200)

    def test_forbidden_module_redirects_to_dashboard(self):
        response = self.client.get("/accounting/entries/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/")

    def test_anonymous_user_is_redirected_to_login(self):
        self.client.logout()
        response = self.client.get("/inventory/products/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/core/login/", response.url)

    def test_superuser_bypasses_matrix(self):
        admin = User.objects.create_superuser(username="root", password="123456")
        self.client.force_login(admin)
        self.assertEqual(self.client.get("/sales/customers/").status_code, 200)
        self.assertTrue(admin.can("accounting", "approve"))

    def test_logout_redirects_to_login_and_ends_session(self):
        self.client.force_login(self.store_user)
        response = self.client.get("/core/logout/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/core/login/")
        after = self.client.get("/")
        self.assertEqual(after.status_code, 302)
        self.assertIn("/core/login/", after.url)


class DashboardTests(ERPTestBase):
    def test_dashboard_renders_for_limited_role(self):
        self.client.force_login(self.store_user)
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "لوحة المتابعة")

    def test_dashboard_renders_for_manager(self):
        self.client.force_login(self.manager)
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
