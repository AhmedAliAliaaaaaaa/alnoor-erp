# A6 — عقد التكامل بين الوحدات

**الإصدار:** 1.0
**الحالة:** مطابق للكود الحالي
**القاعدة:** لا تستدعي وحدة جداول وحدة أخرى مباشرة للتعديل؛ تستدعي الدوال المعلنة هنا فقط.

---

## 1. النواة (core) — مالك: الطالب 1

| الدالة | المدخلات | المخرج | الأخطاء | المستخدمون |
|---|---|---|---|---|
| `next_doc(doc_type, prefix_attr=None, prefix=None)` | نوع المستند، اسم حقل البادئة أو بادئة صريحة | رقم مستند جديد `PREFIX-00001` | لا يرفع أخطاء متوقعة |كل الوحدات |
| `audit(user, action, obj=None, details="", request=None)` | المستخدم، الإجراء، الكيان، التفاصيل، الطلب | سجل `AuditLog` | — | كل الوحدات |
| `perm_required(module, action)` | الوحدة والإجراء | مزين عرض يحمي الصفحة | تحويل إلى اللوحة عند عدم الصلاحية | كل العروض |
| `any_perm_required(*pairs)` | أزواج (وحدة، إجراء) | مزين يسمح بأي صلاحية | تحويل إلى اللوحة | التقارير |
| `User.can(module, action)` | الوحدة والإجراء | `bool` | — | الصلاحيات والقوالب |
| `CompanySettings.get()` | — | إعدادات الشركة (سجل وحيد) | — | كل الوحدات |

**ملاحظة:** `next_doc` يستخدم `select_for_update` داخل معاملة، فلا تتكرر الأرقام ولا تحدث فجوات حتى مع طلبات متزامنة.

---

## 2. المخزون (inventory) — مالك: الطالب 2

| الدالة | المدخلات | المخرج | الأخطاء |
|---|---|---|---|
| `record_movement(*, product, warehouse, movement_type, direction, quantity, reason, unit_cost, source_type, source_id, source_number, user)` | منتج، مستودع، نوع، اتجاه، كمية، سبب، تكلفة، مستند، مستخدم | `StockMovement` أو `None` للخدمات | `StockError` إذا الكمية ≤ 0 أو الرصيد لا يكفي |
| `receive_stock(*, product, warehouse, quantity, unit_cost=None, reason="", source_type="", source_id="", source_number="", user=None)` | كما أعلاه | حركة استلام | `StockError` |
| `deliver_stock(*, product, warehouse, quantity, ...)` | كما أعلاه | حركة تسليم | `StockError` إذا الرصيد لا يكفي |
| `transfer_stock(*, product, from_warehouse, to_warehouse, quantity, reason="", user=None)` | منتج، مستودعان، كمية | حركتان متعاكستان | `StockError` لنفس المستودع أو نقص الرصيد |
| `adjust_stock(*, product, warehouse, direction, quantity, reason, user=None)` | منتج، مستودع، اتجاه، كمية، سبب | حركة + قيد تسوية | `StockError` دون سبب |
| `stock_total(product, warehouse=None)` | منتج، مستودع اختياري | `Decimal` الرصيد | — |
| `reserved_quantity(product)` | منتج | `Decimal` المحجوز المؤكد غير المسلّم | — |
| `available_qty(product, warehouse=None)` | منتج | `Decimal` المتاح للبيع، `None` للخدمات | — |
| `low_stock_products()` | — | قائمة منتجات تحت الحد | — |

**المستخدمون:** sales (المتاح والتسليم)، purchases (الاستلام والمخزون المنخفض)، production (الاستهلاك والاستلام)، accounting (تسويات).

---

## 3. المحاسبة (accounting) — مالك: الطالب 5

| الدالة | المدخلات | المخرج | الأخطاء |
|---|---|---|---|
| `post_entry(*, date, description, lines, reference_type="", reference_id="", reference_number="", user=None)` | تاريخ، بيان، بنود `{account, debit, credit, description}`، مرجع المستند | `JournalEntry` مرحّل | `ValidationError` لقيد غير متوازن/صفر/سالب/حساب مفقود |
| `reverse_entry(entry, user=None)` | قيد مرحّل | القيد العكسي، والأصل يصبح `void` | `ValidationError` إذا كان ملغى |
| `account_balance(code, as_of=None)` | رمز الحساب، تاريخ اختياري | `Decimal` الرصيد | — |
| `trial_balance(as_of=None)` | تاريخ اختياري | `(rows, total_debit, total_credit)` | — |
| `income_statement(date_from, date_to)` | فترة | `{revenue, expenses, totals, net_profit}` | — |
| `create_payment(*, payment_type, party_id, party_name, date, amount, method, account, allocations, notes="", user=None)` | نوع الدفعة، الطرف، المبلغ، الحساب، التوزيعات | `Payment` + قيد + تحديث الفواتير | `ValidationError` لمبلغ غير صالح أو توزيع أكبر من الدفعة |
| `get_account(code)` | رمز | `Account` | `ValidationError` إذا غير موجود |

**المستخدمون:** sales، purchases، inventory، hr، production (كلهم يمررون `lines` فقط).

**ملاحظة تصميم:** `create_payment` يستدعي `sales.services.apply_invoice_payment` أو `purchases.services.apply_bill_payment` بحسب `document_type`، لتبقى ملكية تحديث الفاتورة لصاحبها.

---

## 4. المبيعات (sales) — مالك: الطالب 3

| الدالة | المدخلات | المخرج | الأخطاء |
|---|---|---|---|
| `create_quote(*, customer, date, valid_until, notes, lines, user)` | عميل، تاريخان، بنود | `Quote` مسودة | `ValidationError` بلا بنود أو كمية ≤ 0 |
| `convert_quote_to_order(quote, user)` | عرض سعر | `SalesOrder` مسودة + العرض مقبول | `ValidationError` إن حُوّل سابقاً |
| `confirm_order(order, user, allow_shortage=False)` | أمر بيع | قائمة النقص، الأمر مؤكد | `ValidationError` لنقص المخزون دون سماح |
| `deliver_order(order, warehouse, quantities, user, date=None, notes="")` | أمر مؤكد، مستودع، كميات لكل بند | `Delivery` + حركات مخزون + قيد COGS | `ValidationError` لكمية أكبر من المتبقي أو أمر غير مؤكد |
| `invoice_order(order, user, date=None)` | أمر مؤكد/مسلّم | `Invoice` + قيد إيراد | `ValidationError` بلا كميات مسلّمة غير مفوترة |
| `apply_invoice_payment(invoice_id, amount)` | معرف فاتورة، مبلغ | تحديث `paid_amount` والحالة | `ValidationError` لفاتورة ملغاة |
| `cancel_order(order, user)` | أمر | إلغاء | `ValidationError` بعد تسليم |
| `credit_warning(customer, extra_amount)` | عميل، مبلغ إضافي | نص تحذير أو `None` | — |
| `customer_statement(customer)` | عميل | فواتير ودفعات ورصيد | — |
| `sales_summary(date_from, date_to)` | فترة | إجماليات حسب العميل والمنتج والفواتير | — |

**يستخدم:** `inventory.available_qty/deliver_stock`، `accounting.post_entry`، `core.next_doc`، `core.audit`.

---

## 5. المشتريات (purchases) — مالك: الطالب 4

| الدالة | المدخلات | المخرج | الأخطاء |
|---|---|---|---|
| `create_purchase_order(*, supplier, date, notes, lines, user)` | مورد، تاريخ، بنود | `PurchaseOrder` مسودة + `requires_approval` | `ValidationError` بلا بنود |
| `submit_purchase_order(order, user)` | أمر مسودة | بانتظار الاعتماد أو معتمد تلقائياً | `ValidationError` لحالة غير مناسبة |
| `approve_purchase_order(order, user)` | أمر بانتظار الاعتماد | أمر معتمد | `ValidationError` إذا المنشئ هو المعتمد |
| `receive_goods(order, warehouse, quantities, user, date=None, notes="")` | أمر معتمد، مستودع، كميات | `GoodsReceipt` + حركات استلام | `ValidationError` لكمية أكبر من المطلوب |
| `create_supplier_bill(order, user, date=None)` | أمر معتمد/مستلم | `SupplierBill` + قيد مستحق | `ValidationError` بلا كميات مستلمة غير مفوترة |
| `apply_bill_payment(bill_id, amount)` | معرف فاتورة مورد، مبلغ | تحديث `paid_amount` والحالة | `ValidationError` لفاتورة ملغاة |
| `cancel_purchase_order(order, user)` | أمر | إلغاء | `ValidationError` بعد استلام أو فوترة |
| `generate_reorder_drafts(user)` | مستخدم | مسودات أوامر مجمعة حسب المورد | — |

**يستخدم:** `inventory.receive_stock/low_stock_products`، `accounting.post_entry`، `core.Next_doc/audit`.

---

## 6. الموارد البشرية (hr) — مالك: الطالب 6

| الدالة | المدخلات | المخرج | الأخطاء |
|---|---|---|---|
| `create_payroll(period_start, period_end, user, notes="")` | فترة | `PayrollRun` مسودة + قسائم | `ValidationError` لفترة مكررة أو بلا موظفين |
| `submit_payroll_for_review(payroll, user)` | مسودة | مراجعة | `ValidationError` لحالة غير مناسبة |
| `approve_payroll(payroll, user)` | مسير مراجعة | معتمد | `ValidationError` إذا المنشئ هو المعتمد |
| `post_payroll(payroll, user)` | مسير معتمد | قيد رواتب + حالة مرحّل | `ValidationError` لحالة غير مناسبة |
| `cancel_payroll(payroll, user)` | مسودة/مراجعة | ملغى | `ValidationError` بعد الترحيل |
| `create_leave_request(*, employee, leave_type, date_from, date_to, reason, user)` | موظف، نوع، فترة | `LeaveRequest` | `ValidationError` لتواريخ غير صحيحة |
| `decide_leave(leave, user, approve=True)` | طلب | معتمد/مرفوض | `ValidationError` لحالة غير مناسبة |
| `payroll_summary(payroll)` | مسير | ملخص حسب القسم | — |

**يستخدم:** `accounting.post_entry`، `core.next_doc/audit`.

---

## 7. الإنتاج (production) — مالك: الوحدة الإضافية

| الدالة | المدخلات | المخرج | الأخطاء |
|---|---|---|---|
| `create_bom(*, product, labor_cost_per_unit, overhead_cost_per_unit, notes, lines, user)` | منتج نهائي، تكاليف، مكونات | `BillOfMaterials` | `ValidationError` بلا مكونات أو تكرار |
| `create_production_order(*, product, quantity, raw_warehouse, finished_warehouse, start_date, due_date, notes, user)` | منتج، كمية، مستودعان، تواريخ | `ProductionOrder` مخطط | `ValidationError` لكمية ≤ 0 |
| `start_production(order, user)` | أمر مخطط | قيد التنفيذ | `ValidationError` لحالة غير مناسبة |
| `complete_production(order, user)` | أمر قيد التنفيذ | مكتمل + استهلاك + استلام + قيد تكلفة | `ValidationError` لنقص المواد |
| `cancel_production(order, user)` | أمر غير مكتمل | ملغى | `ValidationError` بعد الإكمال |
| `shortage_rows(order)` | أمر | صفوف المكونات مع المطلوب/المتاح/النقص | — |

**يستخدم:** `inventory.deliver_stock/receive_stock`، `accounting.post_entry`، `core.next_doc/audit`.

---

## 8. قاعدة الإصدارات

- أي تغيير في توقيع دالة أو معناها يستلزم رفع الإصدار إلى 1.1 وتحديث هذا الملف والوحدات المستخدمة.
- لا تُحذف دالة عامة قبل إصدار إشعار وتحديث كل المستدعين.
- الاختبارات الآلية هي التحقق التنفيذي من هذا العقد.
