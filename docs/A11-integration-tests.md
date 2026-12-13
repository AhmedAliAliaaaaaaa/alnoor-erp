# A11 — مجموعة اختبارات التكامل

## 1. التشغيل

```powershell
python manage.py test
```

الاختبارات في `core/tests.py`، وتُبنى على قاعدة بيانات اختبار مستقلة، ولا تعتمد على `db.sqlite3` أو `seed_demo`. كل اختبار يعمل داخل معاملة تُلغى بعده.

## 2. تغطية سير العمل الكامل

| # | الاختبار | السير | التحقق |
|---|---|---|---|
| 1 | `DocumentSequenceTests.test_numbers_are_sequential_without_gaps` | الترقيم | 3 مستندات متتالية بلا فجوة |
| 2 | `DocumentSequenceTests.test_sequence_is_per_document_type` | الترقيم | عدّاد مستقل لكل نوع |
| 3 | `JournalTests.test_unbalanced_entry_is_rejected_and_not_saved` | المحاسبة | رفض غير المتوازن وعدم حفظه |
| 4 | `JournalTests.test_posting_then_reversal_restores_balance` | المحاسبة | العكس يعيد الرصيد إلى صفر |
| 5 | `JournalTests.test_trial_balance_is_always_balanced` | المحاسبة | مدين = دائن |
| 6 | `SalesCycleTests.test_full_cycle_updates_stock_and_creates_balanced_invoice` | البيع الكامل | مخزون 10→8، فاتورة 300+45=345، قيد AR/إيراد/ضريبة |
| 7 | `SalesCycleTests.test_partial_payment_updates_invoice_status` | دفعة جزئية | مدفوع 100، حالة جزئية، متبقي 245 |
| 8 | `SalesCycleTests.test_cannot_confirm_order_beyond_available_stock` | نقص المخزون | رفض التأكيد |
| 9 | `PurchaseCycleTests.test_below_threshold_is_auto_approved` | شراء دون الحد | اعتماد تلقائي |
| 10 | `PurchaseCycleTests.test_above_threshold_requires_independent_approval` | شراء فوق الحد | بانتظار الاعتماد + منع اعتماد المنشئ + اعتماد المدير |
| 11 | `PurchaseCycleTests.test_receipt_and_bill_increase_stock_and_payables` | استلام وفاتورة | مخزون 10→15، فاتورة 287.50، AP 287.50 |
| 12 | `PayrollTests.test_creator_cannot_approve_payroll` | اعتماد الرواتب | منع الاعتماد الذاتي |
| 13 | `PayrollTests.test_payroll_cycle_posts_salary_entry` | دورة الرواتب | صافي 1,200، حالة مرحّل، قيد 5300/2300 |
| 14 | `ProductionTests.test_production_consumes_components_and_receives_finished_goods` | الإنتاج | مواد 50→44، منتج تام 3، تكلفة 81، قيد متوازن |
| 15 | `PermissionTests.test_allowed_module_is_accessible` | الصلاحيات | صفحة مسموحة 200 |
| 16 | `PermissionTests.test_forbidden_module_redirects_to_dashboard` | الصلاحيات | تحويل عند عدم الصلاحية |
| 17 | `PermissionTests.test_anonymous_user_is_redirected_to_login` | المصادقة | تحويل إلى `/core/login/` |
| 18 | `PermissionTests.test_superuser_bypasses_matrix` | الصلاحيات | تجاوز المدير الأعلى |
| 19 | `DashboardTests.test_dashboard_renders_for_limited_role` | اللوحة | دور محدود يرى لوحته |
| 20 | `DashboardTests.test_dashboard_renders_for_manager` | اللوحة | المدير يرى لوحته |
| 21 | `PermissionTests.test_logout_redirects_to_login_and_ends_session` | تسجيل الخروج | تحويل إلى `/core/login/` وإنهاء الجلسة |

## 3. حالات الفشل المغطاة

- قيد غير متوازن.
- قيد بقيمة صفر (غير مباشر عبر التحقق).
- تأكيد بيع يتجاوز المتاح.
- اعتماد منشئ أمر الشراء لأمره.
- اعتماد منشئ مسير الرواتب لمسيره.
- إنتاج بمواد غير كافية.
- وصول مستخدم بلا صلاحية إلى وحدة أخرى.
- وصول زائر غير مسجل.

## 4. البناء والتحقق اليدوي

الاختبارات تستخدم بيانات مصغرة محددة لكل حالة. للتحقق من قصة البيانات التجريبية الكاملة:

```powershell
python manage.py seed_demo --reset
python manage.py shell -c "from accounting.services import trial_balance; r,d,c=trial_balance(); assert d==c, (d,c); print('balanced', d)"
python manage.py check
```

## 5. ما لا تغطيه الاختبارات الحالية

- اختبارات واجهة المتصفح (Selenium) — غير مطلوبة، والتحقق عبر `manage.py test` و79 مساراً تم فحصها يدوياً.
- اختبارات التزامن الفعلية على PostgreSQL (قفل الترقيم مُختبر منطقياً فقط).
- اختبارات الأداء تحت حمل.
- اختبارات الطباعة البصرية (PDF) — القوالب موجودة وتُفتح، لكن لا مقارنة صور.
