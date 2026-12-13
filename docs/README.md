# مخرجات مشروع ERP — دليل المجلد

هذا المجلد يجمع مخرجات الفريق (A1–A14) ومخرجات كل وحدة (B1–B9). جميع المخططات مكتوبة بصيغة **Mermaid** داخل ملفات Markdown، وهي ملفات مصدرية قابلة للتحديث وليست صوراً فقط.

## خريطة المخرجات

| المخرج | الملف | المحتوى |
|---|---|---|
| A1 | [A1-requirements.md](A1-requirements.md) | النطاق، الأدوار، قواعد العمل السبع، المتطلبات المرقمة، المتطلبات غير الوظيفية، المسرد |
| A2 | [A2-architecture.md](A2-architecture.md) | بنية Django، تطبيق لكل وحدة، طبقة الخدمات، اتجاهات الاعتماد |
| A3 | [A3-use-cases.md](A3-use-cases.md) | مخطط حالات الاستخدام العام وجدول الأدوار |
| A4 | [A4-permissions.md](A4-permissions.md) | مصفوفة الصلاحيات الكاملة المطابقة للكود |
| A5 | [A5-erd.md](A5-erd.md) | ERD عام وقاموس البيانات وقواعد التسمية |
| A6 | [A6-integration-contract.md](A6-integration-contract.md) | عقد التكامل بين الوحدات (الإصدار 1.0) |
| A7 | [A7-workflows.md](A7-workflows.md) | مخططات تسلسل البيع والشراء وإعادة الطلب والرواتب ونهاية الشهر |
| A8 | [A8-accounting-rules.md](A8-accounting-rules.md) | جدول القيود المحاسبية لكل حدث مالي |
| A9 | [A9-repo-workflow.md](A9-repo-workflow.md) | قواعد المستودع والفروع والمراجعة والفحص الآلي |
| A10 | [A10-demo-data.md](A10-demo-data.md) | البيانات التجريبية المشتركة وأمر التحميل |
| A11 | [A11-integration-tests.md](A11-integration-tests.md) | اختبارات التكامل وحالات الاختبار |
| A12 | [A12-demo-script.md](A12-demo-script.md) | سيناريو العرض الحي خطوة بخطوة |
| A13 | [A13-final-doc.md](A13-final-doc.md) | دليل التثبيت والاستخدام والبنية والقيود |
| A14 | [A14-retrospective.md](A14-retrospective.md) | المراجعة الختامية للفريق |

## مخرجات الوحدات (B1–B9)

| الوحدة | الملف |
|---|---|
| النواة والمستخدمون | [modules/core.md](modules/core.md) |
| المخزون | [modules/inventory.md](modules/inventory.md) |
| المبيعات والعملاء | [modules/sales.md](modules/sales.md) |
| المشتريات والموردون | [modules/purchases.md](modules/purchases.md) |
| المحاسبة | [modules/accounting.md](modules/accounting.md) |
| الموارد البشرية والرواتب | [modules/hr.md](modules/hr.md) |
| الإنتاج والخدمات | [modules/production.md](modules/production.md) |
| لوحة المؤشرات والتقارير | [modules/reports.md](modules/reports.md) |

## ملفات التسليم الفردي

| الطالب | الوحدة | الملف |
|---|---|---|
| الطالب 1 | النواة والمستخدمون | [students/student-1.md](students/student-1.md) |
| الطالب 2 | المخزون + الإنتاج + A10 | [students/student-2.md](students/student-2.md) |
| الطالب 3 | المبيعات + A7 (البيع) | [students/student-3.md](students/student-3.md) |
| الطالب 4 | المشتريات + A7 (الشراء) | [students/student-4.md](students/student-4.md) |
| الطالب 5 | المحاسبة + A8 وA7 (نهاية الشهر) | [students/student-5.md](students/student-5.md) |
| الطالب 6 | الموارد البشرية والتقارير + A11 وA12 | [students/student-6.md](students/student-6.md) |

انظر [students/README.md](students/README.md) للتوزيع الكامل ومصفوفة ملكية المخرجات.

## منهجية التوثيق

- **الكود هو المصدر النهائي للحقيقة**؛ عند اختلاف وثيقة مع الكود يُصحح المستند.
- كل مخططات Mermaid موجودة داخل المستند نفسه، ويمكن تصديرها إلى PNG/SVG من أي محرر يدعم Mermaid.
- كل وحدة لها ملف README مستقل يغطي: ماذا تفعل، ماذا تقدم لغيرها، كيف تُختبر، القرارات، القيود.
- الاختبارات الآلية موجودة في `core/tests.py` وتعمل بأمر `python manage.py test`.
