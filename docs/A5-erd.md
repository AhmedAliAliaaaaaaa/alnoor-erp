# A5 — ERD العام وقاموس البيانات

## 1. مخطط الكيانات والعلاقات

> المخطط أدناه مولد يدوياً من نماذج Django. يمكن توليد نسخة آلية عبر `django-extensions` ومقارنتها. الألوان في النسخة المصدرية (Mermaid) تمثل الوحدة المالكة عبر التجميع في العناوين.

```mermaid
erDiagram
    ROLE ||--o{ USER : role
    ROLE ||--o{ ROLE_PERMISSION : grants
    USER ||--o{ AUDIT_LOG : writes

    CATEGORY ||--o{ PRODUCT : classifies
    WAREHOUSE ||--o{ STOCK_LEVEL : stores
    PRODUCT ||--o{ STOCK_LEVEL : balance
    PRODUCT ||--o{ STOCK_MOVEMENT : moves
    WAREHOUSE ||--o{ STOCK_MOVEMENT : at
    USER ||--o{ STOCK_MOVEMENT : creates

    CUSTOMER ||--o{ QUOTE : requests
    QUOTE ||--o{ QUOTE_LINE : contains
    PRODUCT ||--o{ QUOTE_LINE : priced
    CUSTOMER ||--o{ SALES_ORDER : places
    QUOTE ||--o{ SALES_ORDER : converts
    SALES_ORDER ||--o{ SALES_ORDER_LINE : contains
    PRODUCT ||--o{ SALES_ORDER_LINE : ordered
    SALES_ORDER ||--o{ DELIVERY : delivers
    WAREHOUSE ||--o{ DELIVERY : from
    DELIVERY ||--o{ DELIVERY_LINE : contains
    SALES_ORDER_LINE ||--o{ DELIVERY_LINE : fulfilled
    PRODUCT ||--o{ DELIVERY_LINE : shipped
    CUSTOMER ||--o{ INVOICE : billed
    SALES_ORDER ||--o{ INVOICE : invoiced
    JOURNAL_ENTRY ||--o{ INVOICE : posts
    INVOICE ||--o{ INVOICE_LINE : contains
    PRODUCT ||--o{ INVOICE_LINE : billed

    SUPPLIER ||--o{ SUPPLIER_PRODUCT : supplies
    PRODUCT ||--o{ SUPPLIER_PRODUCT : sourced
    SUPPLIER ||--o{ PURCHASE_ORDER : receives
    PURCHASE_ORDER ||--o{ PURCHASE_ORDER_LINE : contains
    PRODUCT ||--o{ PURCHASE_ORDER_LINE : ordered
    PURCHASE_ORDER ||--o{ GOODS_RECEIPT : receives
    WAREHOUSE ||--o{ GOODS_RECEIPT : into
    GOODS_RECEIPT ||--o{ GOODS_RECEIPT_LINE : contains
    PURCHASE_ORDER_LINE ||--o{ GOODS_RECEIPT_LINE : fulfilled
    PRODUCT ||--o{ GOODS_RECEIPT_LINE : received
    SUPPLIER ||--o{ SUPPLIER_BILL : bills
    PURCHASE_ORDER ||--o{ SUPPLIER_BILL : invoiced
    JOURNAL_ENTRY ||--o{ SUPPLIER_BILL : posts
    SUPPLIER_BILL ||--o{ SUPPLIER_BILL_LINE : contains
    PRODUCT ||--o{ SUPPLIER_BILL_LINE : billed

    ACCOUNT ||--o{ ACCOUNT : parent
    ACCOUNT ||--o{ JOURNAL_LINE : used
    JOURNAL_ENTRY ||--o{ JOURNAL_LINE : contains
    ACCOUNT ||--o{ PAYMENT : paid_from
    JOURNAL_ENTRY ||--o{ PAYMENT : posts
    PAYMENT ||--o{ PAYMENT_ALLOCATION : allocates

    DEPARTMENT ||--o{ EMPLOYEE : employs
    USER ||--o| EMPLOYEE : profile
    EMPLOYEE ||--o{ EMPLOYEE_SALARY_ITEM : has
    SALARY_COMPONENT ||--o{ EMPLOYEE_SALARY_ITEM : type
    EMPLOYEE ||--o{ LEAVE_REQUEST : requests
    LEAVE_TYPE ||--o{ LEAVE_REQUEST : type
    PAYROLL_RUN ||--o{ PAYSLIP : generates
    EMPLOYEE ||--o{ PAYSLIP : paid
    PAYSLIP ||--o{ PAYSLIP_LINE : contains
    SALARY_COMPONENT ||--o{ PAYSLIP_LINE : type
    JOURNAL_ENTRY ||--o{ PAYROLL_RUN : posts

    PRODUCT ||--o| BILL_OF_MATERIALS : has
    BILL_OF_MATERIALS ||--o{ BILL_OF_MATERIALS_LINE : contains
    PRODUCT ||--o{ BILL_OF_MATERIALS_LINE : component
    PRODUCT ||--o{ PRODUCTION_ORDER : produces
    BILL_OF_MATERIALS ||--o{ PRODUCTION_ORDER : uses
    WAREHOUSE ||--o{ PRODUCTION_ORDER : raw
    WAREHOUSE ||--o{ PRODUCTION_ORDER : finished
    JOURNAL_ENTRY ||--o{ PRODUCTION_ORDER : posts
```

## 2. قاموس البيانات

### 2.1 النواة (core)

| الجدول | العمود | النوع | إلزامي | المعنى |
|---|---|---|:---:|---|
| `core_role` | `id` | BigAuto | ✓ | المعرف |
| | `name` | varchar(80) unique | ✓ | اسم الدور |
| | `slug` | slug unique | ✓ | معرف ثابت للكود |
| | `is_system` | bool | ✓ | دور نظام محمي |
| `core_rolepermission` | `role_id` | FK Role | ✓ | الدور |
| | `module` | varchar(30) | ✓ | الوحدة |
| | `action` | varchar(20) | ✓ | الإجراء |
| | `allowed` | bool | ✓ | مسموح |
| `core_user` | `id` | BigAuto | ✓ | المستخدم |
| | `username` | varchar unique | ✓ | اسم الدخول |
| | `password` | varchar | ✓ | كلمة مرور مشفرة |
| | `role_id` | FK Role | — | الدور |
| | `is_locked` | bool | ✓ | مقفل بعد محاولات فاشلة |
| | `failed_login_attempts` | int | ✓ | عداد المحاولات |
| `core_companysettings` | `id` | int = 1 | ✓ | سجل وحيد |
| | `name/address/phone/email` | varchar | — | بيانات الشركة |
| | `currency` | varchar(10) | ✓ | العملة |
| | `tax_rate` | decimal(5,2) | ✓ | نسبة الضريبة |
| | `fiscal_year_start` | date | — | بداية السنة |
| | `po_approval_threshold` | decimal(14,2) | ✓ | حد اعتماد الشراء |
| | `*_prefix` | varchar(10) | ✓ | بادئات المستندات |
| `core_documentsequence` | `doc_type` | varchar(30) unique | ✓ | نوع المستند |
| | `prefix` | varchar(10) | ✓ | البادئة |
| | `next_number` | int | ✓ | الرقم التالي |
| `core_auditlog` | `user_id` | FK User | — | المستخدم |
| | `action` | varchar(80) | ✓ | الإجراء |
| | `model_name/object_id` | varchar | — | الكيان |
| | `details` | text | — | التفاصيل |
| | `ip_address` | inet | — | عنوان IP |
| | `created_at` | datetime | ✓ | الوقت |

### 2.2 المخزون (inventory)

| الجدول | العمود | النوع | إلزامي | المعنى |
|---|---|---|:---:|---|
| `inventory_category` | `name` | varchar(100) unique | ✓ | اسم الفئة |
| `inventory_warehouse` | `name/code` | varchar unique | ✓ | اسم/رمز المستودع |
| | `is_active` | bool | ✓ | نشط |
| `inventory_product` | `sku` | varchar(40) unique | ✓ | رمز الصنف |
| | `name` | varchar(150) | ✓ | الاسم |
| | `category_id` | FK Category | ✓ | الفئة |
| | `unit` | varchar(20) | ✓ | الوحدة |
| | `cost_price` | decimal(14,2) | ✓ | التكلفة |
| | `sale_price` | decimal(14,2) | ✓ | سعر البيع |
| | `reorder_level` | decimal(14,2) | ✓ | الحد الأدنى |
| | `is_service` | bool | ✓ | خدمة بلا مخزون |
| `inventory_stocklevel` | `product_id/warehouse_id` | FK unique together | ✓ | مفتاح مركب |
| | `quantity` | decimal(16,2) | ✓ | الرصيد الحالي |
| `inventory_stockmovement` | `product_id/warehouse_id` | FK | ✓ | المنتج والمستودع |
| | `movement_type` | varchar(20) | ✓ | استلام/تسليم/تحويل/تسوية |
| | `direction` | smallint | ✓ | +1/-1 |
| | `quantity` | decimal(16,2) | ✓ | الكمية |
| | `unit_cost` | decimal(14,2) | ✓ | تكلفة الوحدة |
| | `reason` | varchar(255) | — | السبب |
| | `source_type/source_id/source_number` | varchar | — | المستند المصدر |
| | `created_by_id` | FK User | — | المستخدم |
| | `created_at` | datetime | ✓ | الوقت |

### 2.3 المبيعات (sales)

| الجدول | العمود | النوع | إلزامي | المعنى |
|---|---|---|:---:|---|
| `sales_customer` | `name` | varchar(150) | ✓ | اسم العميل |
| | `payment_terms_days` | int | ✓ | أيام الدفع |
| | `credit_limit` | decimal(14,2) | ✓ | حد الائتمان |
| | `is_active` | bool | ✓ | نشط |
| `sales_quote` | `number` | varchar unique | ✓ | رقم العرض |
| | `customer_id` | FK Customer | ✓ | العميل |
| | `status` | varchar(20) | ✓ | مسودة/مرسل/مقبول/مرفوض/منتهي |
| | `subtotal/tax/total` | decimal(16,2) | ✓ | الإجماليات |
| `sales_quoteline` | `quote_id/product_id` | FK | ✓ | العرض والمنتج |
| | `quantity/unit_price/discount/tax_rate` | decimal | ✓ | البند |
| | `line_total` | decimal(16,2) | ✓ | صافي البند |
| `sales_salesorder` | `number` | varchar unique | ✓ | رقم الأمر |
| | `customer_id/quote_id` | FK | ✓/— | العميل والعرض |
| | `status` | varchar(20) | ✓ | مسودة/مؤكد/جزئي/مسلّم/ملغى |
| | `journal_entry_id` | FK JournalEntry | — | قيد مرتبط إن وجد |
| `sales_salesorderline` | `order_id/product_id` | FK | ✓ | الأمر والمنتج |
| | `quantity/delivered_qty/invoiced_qty` | decimal | ✓ | الكميات |
| | `unit_price/discount/tax_rate/line_total` | decimal | ✓ | السعر وقت البيع |
| `sales_delivery` | `number` | varchar unique | ✓ | رقم التسليم |
| | `order_id/warehouse_id` | FK | ✓ | الأمر والمستودع |
| | `date/notes/created_by_id` | date/text/FK | ✓/— | البيانات |
| `sales_deliveryline` | `delivery_id/order_line_id/product_id` | FK | ✓ | السند والبند |
| | `quantity` | decimal(16,2) | ✓ | الكمية المسلّمة |
| `sales_invoice` | `number` | varchar unique | ✓ | رقم الفاتورة |
| | `customer_id/order_id` | FK | ✓ | العميل والأمر |
| | `date/due_date` | date | ✓ | التاريخ والاستحقاق |
| | `status` | varchar(20) | ✓ | غير مدفوعة/جزئية/مدفوعة/ملغاة |
| | `subtotal/tax/total/paid_amount` | decimal(16,2) | ✓ | المبالغ |
| | `journal_entry_id` | FK JournalEntry | — | القيد |
| `sales_invoiceline` | `invoice_id/product_id` | FK | ✓ | الفاتورة والمنتج |
| | `quantity/unit_price/tax_rate/line_total` | decimal | ✓ | البند |

### 2.4 المشتريات (purchases)

| الجدول | العمود | النوع | إلزامي | المعنى |
|---|---|---|:---:|---|
| `purchases_supplier` | `name` | varchar(150) | ✓ | اسم المورد |
| | `payment_terms_days` | int | ✓ | أيام الدفع |
| `purchases_supplierproduct` | `supplier_id/product_id` | FK unique | ✓ | تسعير المورد |
| | `price/lead_time_days` | decimal/int | ✓ | السعر ومدة التوريد |
| `purchases_purchaseorder` | `number` | varchar unique | ✓ | رقم الأمر |
| | `supplier_id` | FK Supplier | ✓ | المورد |
| | `status` | varchar(20) | ✓ | الحالات السبع |
| | `requires_approval` | bool | ✓ | يتجاوز الحد |
| | `approved_by_id/approved_at` | FK/datetime | — | الاعتماد |
| | `subtotal/tax/total` | decimal(16,2) | ✓ | الإجماليات |
| `purchases_purchaseorderline` | `order_id/product_id` | FK | ✓ | الأمر والمنتج |
| | `quantity/received_qty/billed_qty` | decimal | ✓ | الكميات |
| | `unit_price/tax_rate/line_total` | decimal | ✓ | البند |
| `purchases_goodsreceipt` | `number` | varchar unique | ✓ | رقم المحضر |
| | `order_id/warehouse_id` | FK | ✓ | الأمر والمستودع |
| `purchases_goodsreceiptline` | `receipt_id/order_line_id/product_id` | FK | ✓ | السند |
| | `quantity` | decimal(16,2) | ✓ | المستلم |
| `purchases_supplierbill` | `number` | varchar unique | ✓ | رقم الفاتورة |
| | `supplier_id/order_id` | FK | ✓ | المورد والأمر |
| | `status` | varchar(20) | ✓ | غير مدفوعة/جزئية/مدفوعة/ملغاة |
| | `subtotal/tax/total/paid_amount` | decimal(16,2) | ✓ | المبالغ |
| | `journal_entry_id` | FK JournalEntry | — | القيد |
| `purchases_supplierbillline` | `bill_id/product_id` | FK | ✓ | الفاتورة والمنتج |
| | `quantity/unit_price/tax_rate/line_total` | decimal | ✓ | البند |

### 2.5 المحاسبة (accounting)

| الجدول | العمود | النوع | إلزامي | المعنى |
|---|---|---|:---:|---|
| `accounting_account` | `code` | varchar unique | ✓ | رمز الحساب |
| | `name` | varchar(120) | ✓ | الاسم |
| | `account_type` | varchar(20) | ✓ | أصول/خصوم/حقوق/إيرادات/مصروفات |
| | `parent_id` | FK Account | — | الحساب الأب |
| | `is_active` | bool | ✓ | نشط |
| `accounting_journalentry` | `number` | varchar unique | ✓ | رقم القيد |
| | `date` | date | ✓ | التاريخ |
| | `description` | text | ✓ | البيان |
| | `status` | varchar(20) | ✓ | مرحّل/ملغى |
| | `reference_type/reference_id/reference_number` | varchar | — | المستند المصدر |
| | `reversal_entry_id` | FK self | — | القيد العكسي |
| | `created_by_id` | FK User | — | المنشئ |
| `accounting_journalline` | `entry_id/account_id` | FK | ✓ | القيد والحساب |
| | `debit/credit` | decimal(16,2) | ✓ | مدين/دائن |
| | `description` | varchar(255) | — | بيان البند |
| `accounting_payment` | `number` | varchar unique | ✓ | رقم الدفعة |
| | `payment_type` | varchar(20) | ✓ | عميل/مورد |
| | `party_id/party_name` | int/varchar | ✓ | الطرف (عام بين الوحدتين) |
| | `amount` | decimal(16,2) | ✓ | المبلغ |
| | `method` | varchar(20) | ✓ | نقد/بنك/شيك |
| | `account_id` | FK Account | ✓ | حساب الصندوق/البنك |
| | `journal_entry_id` | FK JournalEntry | ✓ | القيد |
| `accounting_paymentallocation` | `payment_id` | FK Payment | ✓ | الدفعة |
| | `document_type` | varchar(20) | ✓ | فاتورة بيع/فاتورة مورد |
| | `document_id/document_number` | int/varchar | ✓ | المستند |
| | `amount` | decimal(16,2) | ✓ | المخصص |

### 2.6 الموارد البشرية (hr)

| الجدول | العمود | النوع | إلزامي | المعنى |
|---|---|---|:---:|---|
| `hr_department` | `name` | varchar(100) unique | ✓ | القسم |
| | `manager` | varchar(120) | — | المدير |
| `hr_employee` | `number` | varchar(20) unique | ✓ | الرقم الوظيفي |
| | `name` | varchar(150) | ✓ | الاسم |
| | `department_id` | FK Department | — | القسم |
| | `job_title` | varchar(120) | ✓ | المسمى |
| | `hire_date` | date | ✓ | التعيين |
| | `basic_salary/housing/transport/other` | decimal(14,2) | ✓ | الراتب والبدلات |
| | `fixed_deduction` | decimal(14,2) | ✓ | خصم ثابت |
| | `status` | varchar(20) | ✓ | نشط/إجازة/منتهي |
| | `user_id` | OneToOne User | — | حساب المستخدم |
| `hr_salarycomponent` | `name/kind/default_amount` | varchar/decimal | ✓ | بند راتب |
| `hr_employeesalaryitem` | `employee_id/component_id` | FK | ✓ | بند الموظف |
| | `amount` | decimal(14,2) | ✓ | المبلغ |
| `hr_leavetype` | `name/paid/max_days_per_year` | varchar/bool/int | ✓ | نوع الإجازة |
| `hr_leaverequest` | `employee_id/leave_type_id` | FK | ✓ | الطلب |
| | `date_from/date_to` | date | ✓ | الفترة |
| | `status` | varchar(20) | ✓ | بانتظار/معتمد/مرفوض/ملغى |
| `hr_payrollrun` | `number` | varchar unique | ✓ | رقم المسير |
| | `period_start/period_end` | date | ✓ | الفترة |
| | `status` | varchar(20) | ✓ | مسودة/مراجعة/معتمد/مرحّل/ملغى |
| | `employees_count` | int | ✓ | عدد الموظفين |
| | `total_gross/total_deductions/total_net` | decimal(16,2) | ✓ | الإجماليات |
| | `journal_entry_id` | FK JournalEntry | — | القيد |
| `hr_payslip` | `payroll_id/employee_id` | FK unique | ✓ | القسيمة |
| | `basic/housing/transport/other_earnings` | decimal(14,2) | ✓ | الاستحقاقات |
| | `deductions/gross/net` | decimal(14,2) | ✓ | الاستقطاعات والصافي |
| `hr_payslipline` | `payslip_id/component_id` | FK | ✓ | بند القسيمة |
| | `kind/amount` | varchar/decimal | ✓ | النوع والمبلغ |

### 2.7 الإنتاج (production)

| الجدول | العمود | النوع | إلزامي | المعنى |
|---|---|---|:---:|---|
| `production_billofmaterials` | `product_id` | OneToOne Product | ✓ | المنتج النهائي |
| | `labor_cost_per_unit/overhead_cost_per_unit` | decimal(14,2) | ✓ | تكاليف الوحدة |
| `production_billofmaterialsline` | `bom_id/component_id` | FK | ✓ | القائمة والمكوّن |
| | `quantity` | decimal(14,4) | ✓ | الكمية لكل وحدة |
| `production_productionorder` | `number` | varchar unique | ✓ | رقم الأمر |
| | `product_id/bom_id` | FK | ✓ | المنتج والقائمة |
| | `quantity` | decimal(16,2) | ✓ | الكمية المطلوبة |
| | `raw_warehouse_id/finished_warehouse_id` | FK Warehouse | ✓ | المستودعان |
| | `status` | varchar(20) | ✓ | مخطط/قيد التنفيذ/مكتمل/ملغى |
| | `material_cost/labor_cost/overhead_cost/total_cost/unit_cost` | decimal(16,2) | ✓ | التكاليف |
| | `journal_entry_id` | FK JournalEntry | — | القيد |

## 3. قواعد التسمية

| العنصر | القاعدة | مثال |
|---|---|---|
| التطبيقات | حروف صغيرة، مفردة، إنجليزية | `sales`, `accounting` |
| الجداول | `<app>_<model>` تلقائياً من Django | `sales_invoice` |
| النماذج | PascalCase مفرد | `SalesOrder`, `JournalEntry` |
| الحقول | snake_case | `paid_amount`, `unit_cost` |
| المفاتيح الأساسية | `id` من نوع BigAutoField | `id` |
| المفاتيح الأجنبية | `<model>_id` | `customer_id` |
| المبالغ | `decimal(max_digits, 2)` | `decimal(16,2)` |
| الكميات | `decimal(16,2)` (المكوّنات 14,4) | `quantity` |
| الحالات | ثوابت `STATUS_*` + `STATUS_CHOICES` | `Invoice.STATUS_PAID` |
| التواريخ | `_date` للتاريخ، `_at` للوقت | `due_date`, `created_at` |
| أرقام المستندات | `<prefix><5 digits>` | `INV-00001`, `PO-00001` |

## 4. علاقات عبر الوحدات

- `sales.Invoice.journal_entry` → `accounting.JournalEntry` (مفتاح أجنبي مباشر).
- `purchases.SupplierBill.journal_entry` → `accounting.JournalEntry`.
- `hr.PayrollRun.journal_entry` → `accounting.JournalEntry`.
- `production.ProductionOrder.journal_entry` → `accounting.JournalEntry`.
- `accounting.Payment.party_id` و`PaymentAllocation.document_type/document_id` علاقات **عامة** مقصودة لكسر الاعتماد الدائري؛ يتم التحقق من سلامتها في `services` (المبلغ المخصص لا يتجاوز الفاتورة).
- كل المستخدمين في `created_by` و`approved_by` يشيرون إلى `core.User`.
