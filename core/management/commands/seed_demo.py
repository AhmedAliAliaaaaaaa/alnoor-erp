from datetime import date, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounting.models import (
    Account,
    JournalEntry,
    JournalLine,
    Payment,
    PaymentAllocation,
)
from accounting.services import create_payment, post_entry
from core.models import (
    ACTIONS,
    MODULES,
    AuditLog,
    CompanySettings,
    DocumentSequence,
    Role,
    RolePermission,
    User,
)
from hr.models import (
    Department,
    Employee,
    EmployeeSalaryItem,
    LeaveRequest,
    LeaveType,
    PayrollRun,
    Payslip,
    PayslipLine,
    SalaryComponent,
)
from hr.services import (
    approve_payroll,
    create_leave_request,
    create_payroll,
    post_payroll,
    submit_payroll_for_review,
)
from inventory.models import Category, Product, StockLevel, StockMovement, Warehouse
from inventory.services import receive_stock
from production.models import BillOfMaterials, BillOfMaterialsLine, ProductionOrder
from production.services import complete_production, create_bom, create_production_order, start_production
from purchases.models import (
    GoodsReceipt,
    GoodsReceiptLine,
    PurchaseOrder,
    PurchaseOrderLine,
    Supplier,
    SupplierBill,
    SupplierBillLine,
    SupplierProduct,
)
from purchases.services import (
    approve_purchase_order,
    create_purchase_order,
    create_supplier_bill,
    receive_goods,
    submit_purchase_order,
)
from sales.models import (
    Customer,
    Delivery,
    DeliveryLine,
    Invoice,
    InvoiceLine,
    Quote,
    QuoteLine,
    SalesOrder,
    SalesOrderLine,
)
from sales.services import (
    confirm_order,
    convert_quote_to_order,
    create_quote,
    deliver_order,
    invoice_order,
)

D = Decimal
TAX = D("15.00")
PASSWORD = "123456"


def _wipe():
    for model in [
        PayslipLine,
        Payslip,
        PayrollRun,
        LeaveRequest,
        EmployeeSalaryItem,
        Employee,
        LeaveType,
        SalaryComponent,
        Department,
        ProductionOrder,
        BillOfMaterialsLine,
        BillOfMaterials,
        DeliveryLine,
        Delivery,
        InvoiceLine,
        Invoice,
        SalesOrderLine,
        SalesOrder,
        QuoteLine,
        Quote,
        Customer,
        GoodsReceiptLine,
        GoodsReceipt,
        SupplierBillLine,
        SupplierBill,
        PurchaseOrderLine,
        PurchaseOrder,
        SupplierProduct,
        Supplier,
        StockMovement,
        StockLevel,
        Product,
        Category,
        Warehouse,
        PaymentAllocation,
        Payment,
        JournalLine,
        JournalEntry,
        Account,
        AuditLog,
        DocumentSequence,
        User,
        RolePermission,
        Role,
    ]:
        model.objects.all().delete()


class Command(BaseCommand):
    help = "تحميل بيانات تجريبية كاملة لنظام ERP (أدوار، مستخدمون، حسابات، مخزون، مبيعات، مشتريات، رواتب، إنتاج)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="حذف البيانات الحالية وإعادة التحميل من الصفر.")

    @transaction.atomic
    def handle(self, *args, **options):
        if options["reset"]:
            self.stdout.write("حذف البيانات الحالية...")
            _wipe()
        elif User.objects.filter(username="admin").exists():
            self.stdout.write(self.style.WARNING("البيانات التجريبية موجودة مسبقاً. استخدم --reset لإعادة التحميل."))
            return

        today = timezone.localdate()
        self.stdout.write("إنشاء الأدوار والمستخدمين...")
        roles = self._create_roles()
        users = self._create_users(roles)

        company = CompanySettings.get()
        company.name = "شركة النور التجارية"
        company.address = "الرياض - حي العليا - طريق الملك فهد"
        company.phone = "0112345678"
        company.email = "info@alnoor-demo.sa"
        company.currency = "ر.س"
        company.tax_rate = TAX
        company.fiscal_year_start = date(today.year, 1, 1)
        company.po_approval_threshold = D("5000.00")
        company.save()

        self.stdout.write("إنشاء دليل الحسابات...")
        accounts = self._create_accounts()

        self.stdout.write("إنشاء المستودعات والفئات والمنتجات...")
        warehouse, second_warehouse = self._create_warehouses()
        categories = self._create_categories()
        products = self._create_products(categories, users["store"])

        self.stdout.write("إنشاء العملاء والموردين...")
        customers = self._create_customers()
        suppliers = self._create_suppliers()
        self._link_supplier_products(suppliers, products)

        self.stdout.write("إدخال الأرصدة الافتتاحية والمواد...")
        opening_value = self._opening_stock(warehouse, products, users["store"], accounts, today)

        self.stdout.write("إنشاء الموظفين وبنود الرواتب...")
        employees = self._create_employees(users, today)
        leave_types = self._create_leave_types()

        self.stdout.write("تنفيذ دورة مشتريات...")
        purchase_order, bill = self._purchase_cycle(suppliers, products, warehouse, users, company, today)

        self.stdout.write("تنفيذ دورة مبيعات...")
        invoices = self._sales_cycle(customers, products, warehouse, users, accounts, today)

        self.stdout.write("تنفيذ دورة إنتاج...")
        production_order = self._production_cycle(products, warehouse, second_warehouse, users, today)

        self.stdout.write("تسجيل مصروفات تشغيلية...")
        self._operating_expenses(accounts, users["accountant"], today)

        self.stdout.write("توليد واعتماد وترحيل مسير الرواتب...")
        payroll = self._payroll_cycle(employees, users, today)

        self.stdout.write("إنشاء طلبات إجازة...")
        self._leaves(employees, leave_types, users["hr"], today)

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("تم تحميل البيانات التجريبية بنجاح."))
        self.stdout.write(f"  - الشركة: {company.name}")
        self.stdout.write(f"  - الحسابات: {Account.objects.count()} | المنتجات: {Product.objects.count()} | العملاء: {Customer.objects.count()}")
        self.stdout.write(f"  - أمر شراء: {purchase_order.number} | فاتورة مورد: {bill.number}")
        for invoice in invoices:
            self.stdout.write(f"  - فاتورة بيع: {invoice.number} بقيمة {invoice.total} وحالة {invoice.get_status_display()}")
        self.stdout.write(f"  - أمر إنتاج: {production_order.number} بتكلفة {production_order.total_cost}")
        self.stdout.write(f"  - مسير رواتب: {payroll.number} بصافي {payroll.total_net}")
        self.stdout.write(f"  - قيمة المخزون الافتتاحي: {opening_value}")
        self.stdout.write("")
        self.stdout.write("الحسابات التجريبية (كلمة المرور للجميع: 123456):")
        self.stdout.write("  admin / accountant / sales / store / purchasing / hr / manager")

    def _create_roles(self):
        all_codes = {f"{m}.{a}" for m, _ in MODULES for a, _ in ACTIONS}
        definitions = [
            ("مدير النظام", "admin", "صلاحيات كاملة على كل الوحدات", all_codes),
            (
                "المدير",
                "manager",
                "عرض واعتماد في كل الوحدات",
                {f"{m}.view" for m, _ in MODULES}
                | {f"{m}.approve" for m, _ in MODULES}
                | {"reports.view", "core.view"},
            ),
            (
                "المحاسب",
                "accountant",
                "المحاسبة والدفعات والتقارير المالية",
                {f"accounting.{action}" for action, _ in ACTIONS}
                | {"sales.view", "sales.create", "purchases.view", "inventory.view", "reports.view"},
            ),
            (
                "موظف المبيعات",
                "sales",
                "دورة المبيعات والعملاء",
                {f"sales.{action}" for action, _ in ACTIONS}
                | {"inventory.view", "reports.view"},
            ),
            (
                "أمين المستودع",
                "store",
                "المخزون والتسليم والاستلام",
                {f"inventory.{action}" for action, _ in ACTIONS}
                | {"sales.view", "sales.edit", "purchases.view", "purchases.edit", "production.view", "production.edit", "reports.view"},
            ),
            (
                "موظف المشتريات",
                "purchasing",
                "دورة المشتريات والموردين",
                {"purchases.view", "purchases.create", "purchases.edit", "inventory.view", "reports.view"},
            ),
            (
                "موظف الموارد البشرية",
                "hr",
                "الموظفون والإجازات والرواتب",
                {"hr.view", "hr.create", "hr.edit", "reports.view"},
            ),
        ]
        roles = {}
        for name, slug, description, codes in definitions:
            role, _ = Role.objects.update_or_create(
                slug=slug, defaults={"name": name, "description": description, "is_system": True}
            )
            role.set_permissions(codes)
            roles[slug] = role
        return roles

    def _create_users(self, roles):
        definitions = [
            ("admin", "مدير", "النظام", "admin", True),
            ("accountant", "سارة", "العتيبي", "accountant", False),
            ("sales", "خالد", "المطيري", "sales", False),
            ("store", "فهد", "القحطاني", "store", False),
            ("purchasing", "نورة", "الشهري", "purchasing", False),
            ("hr", "ريم", "الغامدي", "hr", False),
            ("manager", "عبدالله", "الحربي", "manager", False),
        ]
        users = {}
        for username, first, last, role_slug, is_superuser in definitions:
            if is_superuser:
                user = User.objects.create_superuser(
                    username=username,
                    password=PASSWORD,
                    email=f"{username}@alnoor-demo.sa",
                    first_name=first,
                    last_name=last,
                )
            else:
                user = User.objects.create_user(
                    username=username,
                    password=PASSWORD,
                    email=f"{username}@alnoor-demo.sa",
                    first_name=first,
                    last_name=last,
                )
            user.role = roles[role_slug]
            user.phone = "05" + str(10000000 + len(users) * 111111)
            user.save()
            users[username] = user
        return users

    def _create_accounts(self):
        data = [
            ("1100", "الصندوق", "asset"),
            ("1110", "البنك الأهلي", "asset"),
            ("1200", "العملاء (ذمم مدينة)", "asset"),
            ("1300", "المخزون", "asset"),
            ("1400", "ضريبة القيمة المضافة - مدخلات", "asset"),
            ("2100", "الموردون (ذمم دائنة)", "liability"),
            ("2200", "ضريبة القيمة المضافة - مخرجات", "liability"),
            ("2300", "رواتب مستحقة", "liability"),
            ("2400", "استقطاعات رواتب", "liability"),
            ("3100", "رأس المال", "equity"),
            ("3200", "أرباح محتجزة", "equity"),
            ("4100", "إيرادات المبيعات", "revenue"),
            ("4200", "إيرادات الخدمات", "revenue"),
            ("5100", "تكلفة البضاعة المباعة", "expense"),
            ("5200", "تسويات المخزون", "expense"),
            ("5300", "مصروف الرواتب والأجور", "expense"),
            ("5400", "مصروف الإيجار", "expense"),
            ("5500", "مصروف المرافق والاتصالات", "expense"),
            ("5600", "مصروف التسويق", "expense"),
        ]
        accounts = {}
        for code, name, account_type in data:
            account, _ = Account.objects.update_or_create(
                code=code, defaults={"name": name, "account_type": account_type, "is_active": True}
            )
            accounts[code] = account
        return accounts

    def _create_warehouses(self):
        main, _ = Warehouse.objects.update_or_create(
            code="WH-01", defaults={"name": "المستودع الرئيسي", "location": "الرياض - المستودع المركزي"}
        )
        second, _ = Warehouse.objects.update_or_create(
            code="WH-02", defaults={"name": "مستودع الفرع", "location": "الرياض - فرع الشمال"}
        )
        return main, second

    def _create_categories(self):
        names = ["إلكترونيات", "أثاث مكتبي", "قرطاسية", "مواد خام", "خدمات"]
        return {
            name: Category.objects.create(name=name, description=f"فئة {name}")
            for name in names
        }

    def _create_products(self, categories, user):
        data = [
            ("EL-001", "لابتوب Dell Latitude", "إلكترونيات", "قطعة", 2800, 3500, 5),
            ("EL-002", "شاشة عرض 24 بوصة", "إلكترونيات", "قطعة", 700, 950, 10),
            ("EL-003", "طابعة ليزر HP", "إلكترونيات", "قطعة", 900, 1200, 4),
            ("EL-004", "لوحة مفاتيح لاسلكية", "إلكترونيات", "قطعة", 90, 140, 15),
            ("EL-005", "ماوس لاسلكي", "إلكترونيات", "قطعة", 45, 75, 20),
            ("EL-006", "قرص SSD 512GB", "إلكترونيات", "قطعة", 220, 320, 10),
            ("FR-001", "كرسي مكتب دوّار", "أثاث مكتبي", "قطعة", 350, 550, 8),
            ("FR-002", "مكتب خشبي تنفيذي", "أثاث مكتبي", "قطعة", 700, 1100, 5),
            ("FR-003", "خزانة ملفات معدنية", "أثاث مكتبي", "قطعة", 500, 800, 4),
            ("FR-004", "طاولة اجتماعات", "أثاث مكتبي", "قطعة", 1200, 1800, 3),
            ("ST-001", "ورق تصوير A4", "قرطاسية", "كرتون", 18, 28, 50),
            ("ST-002", "حبر طابعة أصلي", "قرطاسية", "قطعة", 120, 180, 10),
            ("ST-003", "ملفات أرشفة", "قرطاسية", "قطعة", 6, 10, 40),
            ("ST-004", "أقلام حبر أزرق", "قرطاسية", "قطعة", 2, 4, 100),
            ("RM-001", "خشب MDF", "مواد خام", "قطعة", 90, 120, 30),
            ("RM-002", "قماش تنجيد", "مواد خام", "متر", 40, 60, 40),
            ("RM-003", "مسامير وبراغي", "مواد خام", "كجم", 5, 8, 50),
            ("SV-001", "صيانة أجهزة حاسب", "خدمات", "خدمة", 0, 250, 0),
            ("SV-002", "تركيب شبكات", "خدمات", "خدمة", 0, 500, 0),
            ("SV-003", "تدريب أنظمة ERP", "خدمات", "خدمة", 0, 1000, 0),
        ]
        products = {}
        for sku, name, category, unit, cost, sale, reorder in data:
            is_service = category == "خدمات"
            product = Product.objects.create(
                sku=sku,
                name=name,
                category=categories[category],
                unit=unit,
                cost_price=D(str(cost)),
                sale_price=D(str(sale)),
                reorder_level=D(str(reorder)),
                is_service=is_service,
                created_by=user,
            )
            products[sku] = product
        return products

    def _create_customers(self):
        data = [
            ("شركة الأفق للتجارة", "محمد العسيري", "0551122334", "accounts@alofoq.sa", 30, 50000),
            ("مؤسسة النخيل للمقاولات", "سلطان الدوسري", "0552233445", "info@alnakheel.sa", 45, 30000),
            ("متجر الوفاء", "أحمد الزهراني", "0553344556", "sales@alwafa.sa", 15, 15000),
            ("شركة البناء الحديث", "ياسر الشمري", "0554455667", "ap@modernbuild.sa", 60, 80000),
            ("جامعة المستقبل", "هند العمري", "0555566778", "purchasing@future.edu.sa", 30, 120000),
        ]
        return [
            Customer.objects.create(
                name=name,
                contact_person=contact,
                phone=phone,
                email=email,
                address="الرياض",
                payment_terms_days=terms,
                credit_limit=D(str(limit)),
            )
            for name, contact, phone, email, terms, limit in data
        ]

    def _create_suppliers(self):
        data = [
            ("شركة التقنية للإمداد", "بدر السبيعي", "0123456789", "sales@techsupply.sa", 30),
            ("مصنع الأثاث الوطني", "ماجد العتيبي", "0123456790", "orders@nationalfurniture.sa", 45),
            ("مؤسسة الورق والقرطاسية", "سعد المالكي", "0123456791", "info@paperco.sa", 15),
        ]
        return [
            Supplier.objects.create(
                name=name,
                contact_person=contact,
                phone=phone,
                email=email,
                address="الرياض",
                payment_terms_days=terms,
            )
            for name, contact, phone, email, terms in data
        ]

    def _link_supplier_products(self, suppliers, products):
        tech, furniture, paper = suppliers
        mapping = {
            tech: [("EL-001", 2800), ("EL-002", 700), ("EL-003", 900), ("EL-004", 90), ("EL-005", 45), ("EL-006", 220)],
            furniture: [("FR-001", 350), ("FR-002", 700), ("FR-003", 500), ("FR-004", 1200), ("RM-001", 90), ("RM-002", 40), ("RM-003", 5)],
            paper: [("ST-001", 18), ("ST-002", 120), ("ST-003", 6), ("ST-004", 2)],
        }
        for supplier, items in mapping.items():
            for sku, price in items:
                SupplierProduct.objects.create(
                    supplier=supplier,
                    product=products[sku],
                    price=D(str(price)),
                    lead_time_days=3,
                )

    def _opening_stock(self, warehouse, products, user, accounts, today):
        quantities = {
            "EL-001": 10,
            "EL-002": 3,
            "EL-003": 6,
            "EL-004": 25,
            "EL-005": 40,
            "EL-006": 15,
            "FR-001": 12,
            "FR-002": 8,
            "FR-003": 6,
            "FR-004": 4,
            "ST-001": 120,
            "ST-002": 20,
            "ST-003": 80,
            "ST-004": 200,
            "RM-001": 100,
            "RM-002": 80,
            "RM-003": 400,
        }
        total = Decimal("0")
        for sku, quantity in quantities.items():
            product = products[sku]
            receive_stock(
                product=product,
                warehouse=warehouse,
                quantity=D(str(quantity)),
                unit_cost=product.cost_price,
                reason="رصيد افتتاحي",
                source_type="opening",
                source_number="OPEN-001",
                user=user,
            )
            total += D(str(quantity)) * product.cost_price
        post_entry(
            date=today - timedelta(days=60),
            description="الأرصدة الافتتاحية - مخزون",
            lines=[
                {"account": accounts["1300"], "debit": total, "credit": 0, "description": "مخزون افتتاحي"},
                {"account": accounts["3100"], "debit": 0, "credit": total, "description": "رأس المال"},
            ],
            reference_type="opening",
            reference_number="OPEN-001",
            user=user,
        )
        post_entry(
            date=today - timedelta(days=60),
            description="الأرصدة الافتتاحية - رأس المال النقدي",
            lines=[
                {"account": accounts["1100"], "debit": D("100000.00"), "credit": 0, "description": "رصيد الصندوق"},
                {"account": accounts["1110"], "debit": D("250000.00"), "credit": 0, "description": "رصيد البنك"},
                {"account": accounts["3100"], "debit": 0, "credit": D("350000.00"), "description": "رأس المال"},
            ],
            reference_type="opening",
            reference_number="OPEN-002",
            user=user,
        )
        return total

    def _create_employees(self, users, today):
        departments = {}
        for name, manager in [
            ("الإدارة", "عبدالله الحربي"),
            ("المبيعات", "خالد المطيري"),
            ("المحاسبة", "سارة العتيبي"),
            ("المستودعات", "فهد القحطاني"),
            ("تقنية المعلومات", "محمد الشهري"),
            ("الموارد البشرية", "ريم الغامدي"),
        ]:
            departments[name] = Department.objects.create(name=name, manager=manager)

        data = [
            ("EMP-001", "عبدالله الحربي", "الإدارة", "مدير عام", 18000, 5000, 1500, 1000, 0, "manager"),
            ("EMP-002", "سارة العتيبي", "المحاسبة", "محاسب أول", 9000, 2500, 800, 500, 0, "accountant"),
            ("EMP-003", "خالد المطيري", "المبيعات", "مدير مبيعات", 11000, 3000, 1000, 800, 0, "sales"),
            ("EMP-004", "فهد القحطاني", "المستودعات", "أمين مستودع", 6500, 1800, 600, 400, 0, "store"),
            ("EMP-005", "نورة الشهري", "المبيعات", "تنفيذي مبيعات", 5500, 1500, 500, 300, 0, None),
            ("EMP-006", "ريم الغامدي", "الموارد البشرية", "أخصائي موارد بشرية", 7500, 2000, 700, 400, 0, "hr"),
            ("EMP-007", "محمد الشهري", "تقنية المعلومات", "مهندس شبكات", 8500, 2200, 700, 500, 0, None),
            ("EMP-008", "هند العمري", "المحاسبة", "محاسب", 6000, 1600, 500, 300, 0, None),
            ("EMP-009", "ياسر الشمري", "المبيعات", "مندوب مبيعات", 5000, 1400, 500, 300, 0, None),
            ("EMP-010", "أحمد الزهراني", "المبيعات", "مندوب مبيعات", 5000, 1400, 500, 300, 0, None),
            ("EMP-011", "سلطان الدوسري", "المستودعات", "مساعد مستودع", 4200, 1200, 400, 200, 0, None),
            ("EMP-012", "ماجد العتيبي", "المستودعات", "مساعد مستودع", 4200, 1200, 400, 200, 0, None),
            ("EMP-013", "بدر السبيعي", "تقنية المعلومات", "فني دعم", 5500, 1500, 500, 300, 0, None),
            ("EMP-014", "سعد المالكي", "الإدارة", "سكرتير تنفيذي", 5000, 1400, 500, 300, 0, None),
            ("EMP-015", "منى القحطاني", "المحاسبة", "أمين صندوق", 5200, 1400, 500, 300, 0, None),
            ("EMP-016", "عمر الدوسري", "المبيعات", "مندوب مبيعات", 4800, 1300, 500, 300, 0, None),
            ("EMP-017", "لطيفة العتيبي", "الموارد البشرية", "منسق تدريب", 5000, 1400, 500, 300, 0, None),
            ("EMP-018", "تركي الحربي", "المستودعات", "سائق توصيل", 4000, 1100, 400, 200, 0, None),
            ("EMP-019", "شهد الشهري", "تقنية المعلومات", "محللة نظم", 7000, 1800, 600, 400, 0, None),
            ("EMP-020", "راكان المطيري", "الإدارة", "مسؤول مشتريات", 6500, 1700, 600, 400, 0, None),
        ]
        employees = []
        for number, name, department, title, basic, housing, transport, other, deduction, username in data:
            employee = Employee.objects.create(
                number=number,
                name=name,
                national_id="10" + str(10000000 + int(number[-3:]) * 137),
                phone="05" + str(50000000 + int(number[-3:]) * 127),
                email=f"{number.lower()}@alnoor-demo.sa",
                department=departments[department],
                job_title=title,
                hire_date=today - timedelta(days=400 + int(number[-3:]) * 30),
                basic_salary=D(str(basic)),
                housing_allowance=D(str(housing)),
                transport_allowance=D(str(transport)),
                other_allowance=D(str(other)),
                fixed_deduction=D(str(deduction)),
                bank_account="SA" + str(10000000000000000000 + int(number[-3:])),
                user=users.get(username) if username else None,
            )
            employees.append(employee)

        phone = SalaryComponent.objects.create(name="بدل هاتف", kind="earning", default_amount=D("150.00"))
        insurance = SalaryComponent.objects.create(name="تأمين طبي", kind="deduction", default_amount=D("200.00"))
        for employee in employees[:8]:
            EmployeeSalaryItem.objects.create(employee=employee, component=phone, amount=D("150.00"))
            EmployeeSalaryItem.objects.create(employee=employee, component=insurance, amount=D("200.00"))
        return employees

    def _create_leave_types(self):
        return {
            "annual": LeaveType.objects.create(name="إجازة سنوية", paid=True, max_days_per_year=30),
            "sick": LeaveType.objects.create(name="إجازة مرضية", paid=True, max_days_per_year=15),
            "unpaid": LeaveType.objects.create(name="إجازة بدون راتب", paid=False, max_days_per_year=30),
        }

    def _purchase_cycle(self, suppliers, products, warehouse, users, company, today):
        supplier = suppliers[0]
        lines = [
            {"product": products["EL-001"], "quantity": D("5"), "unit_price": D("2800"), "tax_rate": TAX},
            {"product": products["EL-002"], "quantity": D("5"), "unit_price": D("700"), "tax_rate": TAX},
            {"product": products["EL-006"], "quantity": D("10"), "unit_price": D("220"), "tax_rate": TAX},
        ]
        order = create_purchase_order(
            supplier=supplier,
            date=today - timedelta(days=20),
            notes="أمر شراء تجريبي يتطلب اعتماد المدير لتجاوز الحد",
            lines=lines,
            user=users["purchasing"],
        )
        submit_purchase_order(order, users["purchasing"])
        approve_purchase_order(order, users["manager"])
        quantities = {line.pk: line.quantity for line in order.lines.all()}
        receive_goods(
            order=order,
            warehouse=warehouse,
            quantities=quantities,
            user=users["purchasing"],
            date=today - timedelta(days=18),
            notes="استلام كامل مع فحص الجودة",
        )
        bill = create_supplier_bill(order, users["purchasing"], date=today - timedelta(days=17))
        amount = D("8000.00")
        create_payment(
            payment_type=Payment.TYPE_SUPPLIER,
            party_id=supplier.pk,
            party_name=supplier.name,
            date=today - timedelta(days=10),
            amount=amount,
            method=Payment.METHOD_BANK,
            account=Account.objects.get(code="1110"),
            allocations=[
                {
                    "document_type": PaymentAllocation.DOC_BILL,
                    "document_id": bill.pk,
                    "document_number": bill.number,
                    "amount": amount,
                }
            ],
            notes="سداد جزئي لفاتورة المورد",
            user=users["accountant"],
        )
        return order, bill

    def _sales_cycle(self, customers, products, warehouse, users, accounts, today):
        invoices = []

        quote = create_quote(
            customer=customers[0],
            date=today - timedelta(days=12),
            valid_until=today + timedelta(days=18),
            notes="عرض سعر تجهيز مكتب الإدارة",
            lines=[
                {"product": products["EL-001"], "quantity": D("2"), "unit_price": D("3500"), "tax_rate": TAX},
                {"product": products["EL-002"], "quantity": D("2"), "unit_price": D("950"), "tax_rate": TAX},
                {"product": products["EL-004"], "quantity": D("4"), "unit_price": D("140"), "tax_rate": TAX},
            ],
            user=users["sales"],
        )
        order = convert_quote_to_order(quote, users["sales"])
        confirm_order(order, users["sales"])
        deliver_order(
            order,
            warehouse,
            {line.pk: line.quantity for line in order.lines.all()},
            users["store"],
            date=today - timedelta(days=9),
            notes="تسليم لمقر العميل",
        )
        invoice = invoice_order(order, users["sales"], date=today - timedelta(days=8))
        invoices.append(invoice)
        amount = (invoice.total / D("2")).quantize(D("0.01"))
        create_payment(
            payment_type=Payment.TYPE_CUSTOMER,
            party_id=invoice.customer.pk,
            party_name=invoice.customer.name,
            date=today - timedelta(days=5),
            amount=amount,
            method=Payment.METHOD_BANK,
            account=accounts["1110"],
            allocations=[
                {
                    "document_type": PaymentAllocation.DOC_INVOICE,
                    "document_id": invoice.pk,
                    "document_number": invoice.number,
                    "amount": amount,
                }
            ],
            notes=f"تحصيل جزئي من فاتورة {invoice.number}",
            user=users["accountant"],
        )

        service_quote = create_quote(
            customer=customers[1],
            date=today - timedelta(days=6),
            valid_until=today + timedelta(days=24),
            notes="خدمات تركيب شبكات وتدريب",
            lines=[
                {"product": products["SV-002"], "quantity": D("1"), "unit_price": D("500"), "tax_rate": TAX},
                {"product": products["SV-003"], "quantity": D("1"), "unit_price": D("1000"), "tax_rate": TAX},
            ],
            user=users["sales"],
        )
        service_order = convert_quote_to_order(service_quote, users["sales"])
        confirm_order(service_order, users["sales"])
        deliver_order(
            service_order,
            warehouse,
            {line.pk: line.quantity for line in service_order.lines.all()},
            users["sales"],
            date=today - timedelta(days=4),
            notes="تنفيذ الخدمة في موقع العميل",
        )
        service_invoice = invoice_order(service_order, users["sales"], date=today - timedelta(days=3))
        invoices.append(service_invoice)
        create_payment(
            payment_type=Payment.TYPE_CUSTOMER,
            party_id=service_invoice.customer.pk,
            party_name=service_invoice.customer.name,
            date=today - timedelta(days=2),
            amount=service_invoice.total,
            method=Payment.METHOD_CASH,
            account=accounts["1100"],
            allocations=[
                {
                    "document_type": PaymentAllocation.DOC_INVOICE,
                    "document_id": service_invoice.pk,
                    "document_number": service_invoice.number,
                    "amount": service_invoice.total,
                }
            ],
            notes="تحصيل كامل",
            user=users["accountant"],
        )

        create_quote(
            customer=customers[3],
            date=today - timedelta(days=1),
            valid_until=today + timedelta(days=29),
            notes="عرض سعر أثاث مكاتب - بانتظار رد العميل",
            lines=[
                {"product": products["FR-001"], "quantity": D("10"), "unit_price": D("550"), "tax_rate": TAX},
                {"product": products["FR-002"], "quantity": D("4"), "unit_price": D("1100"), "tax_rate": TAX},
            ],
            user=users["sales"],
        )
        return invoices

    def _production_cycle(self, products, warehouse, second_warehouse, users, today):
        create_bom(
            product=products["FR-001"],
            labor_cost_per_unit=D("80.00"),
            overhead_cost_per_unit=D("30.00"),
            notes="قائمة مواد كرسي مكتب دوّار",
            lines=[
                {"component": products["RM-001"], "quantity": D("2")},
                {"component": products["RM-002"], "quantity": D("1.5")},
                {"component": products["RM-003"], "quantity": D("20")},
            ],
            user=users["store"],
        )
        order = create_production_order(
            product=products["FR-001"],
            quantity=D("10"),
            raw_warehouse=warehouse,
            finished_warehouse=second_warehouse,
            start_date=today - timedelta(days=6),
            due_date=today - timedelta(days=2),
            notes="دفعة إنتاج تجريبية",
            user=users["store"],
        )
        start_production(order, users["store"])
        complete_production(order, users["manager"])
        return order

    def _operating_expenses(self, accounts, accountant, today):
        entries = [
            ("إيجار المقر الشهري", "5400", D("4500.00")),
            ("فاتورة الكهرباء والمياه", "5500", D("850.00")),
            ("حملة تسويقية رقمية", "5600", D("1200.00")),
        ]
        for description, account_code, amount in entries:
            post_entry(
                date=today - timedelta(days=4),
                description=description,
                lines=[
                    {"account": accounts[account_code], "debit": amount, "credit": 0, "description": description},
                    {"account": accounts["1100"], "debit": 0, "credit": amount, "description": description},
                ],
                reference_type="expense",
                reference_number="EXP-DEMO",
                user=accountant,
            )

    def _payroll_cycle(self, employees, users, today):
        last_month_end = today.replace(day=1) - timedelta(days=1)
        period_start = last_month_end.replace(day=1)
        payroll = create_payroll(
            period_start=period_start,
            period_end=last_month_end,
            notes="رواتب الشهر الماضي - بيانات تجريبية",
            user=users["hr"],
        )
        submit_payroll_for_review(payroll, users["hr"])
        approve_payroll(payroll, users["manager"])
        post_payroll(payroll, users["manager"])
        return payroll

    def _leaves(self, employees, leave_types, hr_user, today):
        create_leave_request(
            employee=employees[4],
            leave_type=leave_types["annual"],
            date_from=today + timedelta(days=7),
            date_to=today + timedelta(days=11),
            reason="إجازة سنوية",
            user=hr_user,
        )
        pending = create_leave_request(
            employee=employees[8],
            leave_type=leave_types["sick"],
            date_from=today - timedelta(days=2),
            date_to=today - timedelta(days=1),
            reason="إجازة مرضية بتقرير طبي",
            user=hr_user,
        )
        pending.status = LeaveRequest.STATUS_PENDING
        pending.save(update_fields=["status"])
