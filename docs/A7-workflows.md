# A7 — مخططات سير العمل بين الوحدات

كل المخططات بصيغة Mermaid وتستخدم أسماء دوال عقد التكامل (A6).

## 1. دورة البيع الكاملة

```mermaid
sequenceDiagram
    actor S as موظف المبيعات
    actor W as أمين المستودع
    actor A as المحاسب
    participant SV as sales.views
    participant SS as sales.services
    participant IS as inventory.services
    participant AC as accounting.services
    participant DB as قاعدة البيانات

    S->>SV: إنشاء عرض سعر
    SV->>SS: create_quote(...)
    SS->>DB: Quote + QuoteLine
    S->>SV: تحويل العرض إلى أمر
    SV->>SS: convert_quote_to_order(quote, user)
    SS->>DB: SalesOrder + Lines
    S->>SV: تأكيد الأمر
    SV->>SS: confirm_order(order, user)
    SS->>IS: available_qty(product)
    IS-->>SS: المتاح
    alt المتاح أقل من المطلوب
        SS-->>SV: ValidationError + قائمة النقص
        SV-->>S: خيار تأجيل أو تسليم جزئي
    else المتاح كافٍ
        SS->>DB: status = confirmed
    end
    W->>SV: تسليم الكميات
    SV->>SS: deliver_order(order, warehouse, quantities, user)
    SS->>IS: deliver_stock(...)
    IS->>DB: StockMovement -1 + StockLevel
    SS->>AC: post_entry(COGS 5100/1300)
    AC->>DB: JournalEntry + Lines
    S->>SV: إصدار الفاتورة
    SV->>SS: invoice_order(order, user)
    SS->>AC: post_entry(AR 1200 / Revenue 4100 / VAT 2200)
    SS->>DB: Invoice + Lines (من المسلّم فقط)
    A->>SV: تسجيل دفعة عميل
    SV->>AC: create_payment(...)
    AC->>DB: Payment + PaymentAllocation + قيد
    AC->>SS: apply_invoice_payment(invoice_id, amount)
    SS->>DB: paid_amount + status
```

## 2. دورة الشراء

```mermaid
sequenceDiagram
    actor P as موظف المشتريات
    actor M as المدير
    actor W as أمين المستودع
    actor A as المحاسب
    participant PV as purchases.views
    participant PS as purchases.services
    participant IS as inventory.services
    participant AC as accounting.services
    participant DB as قاعدة البيانات

    P->>PV: إنشاء أمر شراء
    PV->>PS: create_purchase_order(...)
    PS->>DB: PurchaseOrder + Lines + requires_approval
    P->>PV: إرسال الأمر
    PV->>PS: submit_purchase_order(order, user)
    alt الإجمالي أقل من الحد
        PS->>DB: status = approved تلقائياً
    else يتجاوز الحد
        PS->>DB: status = pending
        M->>PV: اعتماد الأمر
        PV->>PS: approve_purchase_order(order, manager)
        alt المعتمد هو المنشئ
            PS-->>PV: ValidationError (منع الاعتماد الذاتي)
        else معتمد مستقل
            PS->>DB: status = approved + approved_by
        end
    end
    W->>PV: استلام البضاعة
    PV->>PS: receive_goods(order, warehouse, quantities, user)
    PS->>IS: receive_stock(...)
    IS->>DB: StockMovement +1 + StockLevel
    PS->>DB: GoodsReceipt + Lines + received_qty
    A->>PV: إصدار فاتورة المورد
    PV->>PS: create_supplier_bill(order, user)
    PS->>AC: post_entry(Inventory 1300 / VAT input 1400 / AP 2100)
    PS->>DB: SupplierBill + Lines
    A->>PV: تسجيل دفعة مورد
    PV->>AC: create_payment(...)
    AC->>PS: apply_bill_payment(bill_id, amount)
    PS->>DB: paid_amount + status
```

## 3. إعادة الطلب من المخزون المنخفض

```mermaid
sequenceDiagram
    actor P as موظف المشتريات
    participant PV as purchases.views
    participant PS as purchases.services
    participant IS as inventory.services
    participant DB as قاعدة البيانات

    P->>PV: فتح شاشة إعادة الطلب
    PV->>IS: low_stock_products()
    IS-->>PV: منتجات تحت الحد
    P->>PV: توليد مسودات أوامر شراء
    PV->>PS: generate_reorder_drafts(user)
    PS->>IS: low_stock_products()
    PS->>DB: قراءة SupplierProduct (أفضل مورد/سعر)
    PS->>DB: PurchaseOrder مسودة لكل مورد + بنود
    PS-->>PV: عدد المسودات المنشأة
    PV-->>P: عرض المسودات للمراجعة والإرسال
```

## 4. الرواتب

```mermaid
sequenceDiagram
    actor H as موظف الموارد البشرية
    actor M as المدير
    participant HV as hr.views
    participant HS as hr.services
    participant AC as accounting.services
    participant DB as قاعدة البيانات

    H->>HV: توليد مسير لشهر
    HV->>HS: create_payroll(period_start, period_end, user)
    HS->>DB: PayrollRun + Payslip + PayslipLine
    H->>HV: إرسال للمراجعة
    HV->>HS: submit_payroll_for_review(payroll, user)
    M->>HV: اعتماد المسير
    HV->>HS: approve_payroll(payroll, manager)
    alt المنشئ هو المعتمد
        HS-->>HV: ValidationError (منع الاعتماد الذاتي)
    else معتمد مستقل
        HS->>DB: status = approved
    end
    M->>HV: ترحيل المسير
    HV->>HS: post_payroll(payroll, manager)
    HS->>AC: post_entry(Salary 5300 / Payable 2300 / Deductions 2400)
    AC->>DB: JournalEntry + Lines
    HS->>DB: status = posted + journal_entry
```

## 5. نهاية الشهر والتقارير

```mermaid
sequenceDiagram
    actor A as المحاسب
    participant AV as accounting.views
    participant AS as accounting.services
    participant SAL as sales.models
    participant PUR as purchases.models
    participant DB as قاعدة البيانات

    A->>AV: ميزان المراجعة
    AV->>AS: trial_balance(as_of)
    AS->>DB: JournalLine + Account
    AS-->>AV: صفوف + إجمالي مدين/دائن
    A->>AV: قائمة الدخل
    AV->>AS: income_statement(from, to)
    AS-->>AV: إيرادات/مصروفات/صافي
    A->>AV: أعمار ديون العملاء
    AV->>SAL: Invoice مفتوحة (unpaid/partial)
    A->>AV: أعمار المستحق للموردين
    AV->>PUR: SupplierBill مفتوحة
    A->>AV: الميزانية العمومية
    AV->>AS: account_balance لكل حساب
    Note over A,DB: يجب أن يتساوى المدين والدائن في ميزان المراجعة
```

## 6. مخطط حالة المستندات الرئيسية

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Confirmed: تأكيد (فحص المخزون)
    Confirmed --> Partial: تسليم جزئي
    Confirmed --> Delivered: تسليم كامل
    Partial --> Partial: تسليم جزئي إضافي
    Partial --> Delivered: اكتمال التسليم
    Delivered --> Invoiced: إصدار فاتورة
    Draft --> Cancelled: إلغاء
    Confirmed --> Cancelled: إلغاء قبل التسليم
    Partial --> Cancelled: إلغاء قبل التسليم
    Invoiced --> Paid: دفعة كاملة
    Invoiced --> PartiallyPaid: دفعة جزئية
    PartiallyPaid --> Paid: إكمال الدفع
    Invoiced --> Void: قيد عكسي/إلغاء
```

> مخططات الحالة التفصيلية لكل مستند (عرض السعر، أمر الشراء، المسير، أمر الإنتاج) موجودة في ملفات الوحدات ضمن `docs/modules/`.
