# A9 — قواعد المستودع وسير العمل

## 1. بنية المجلدات

```
erp/
├── config/                 # إعدادات المشروع والروابط العامة
├── core/                   # وحدة النواة (models/services/views/forms/urls/templates)
├── inventory/
├── sales/
├── purchases/
├── accounting/
├── hr/
├── production/
├── reports/
├── templates/              # قوالب مشتركة + مجلد لكل تطبيق
├── static/css/app.css      # نظام التصميم الموحد
├── docs/                   # مخرجات الفريق A1–A14
│   └── modules/            # مخرجات كل وحدة B1–B9
├── manage.py
├── requirements.txt
├── requirements-dev.txt
└── pyproject.toml
```

- **مجلد لكل وحدة** يحتوي النماذج والخدمات والعروض والنماذج والروابط والاختبارات.
- **لا منطق عمل في القوالب أو العروض**؛ الخدمات فقط.
- القوالب المشتركة في `templates/partials/`، وقوالب كل وحدة في مجلد باسمها.

## 2. الفروع وطلبات الدمج

| العنصر | القاعدة |
|---|---|
| الفرع الرئيسي | `main` — قابل للتشغيل دائماً |
| فرع الميزة | `feature/<module>-<short-desc>` مثل `feature/sales-partial-delivery` |
| فرع الإصلاح | `fix/<module>-<short-desc>` |
| طلب الدمج | عنوان واضح + وصف + رابط المتطلب + خطوات الاختبار |
| المراجعة | مراجع واحد على الأقل من خارج الوحدة، ولا يدمج المؤلف طلبه بنفسه |
| الدمج | Squash merge بعد نجاح الفحوصات |
| الحماية | منع الدفع المباشر إلى `main` |

## 3. الفحص الآلي عند كل طلب دمج

الملف الفعلي في المستودع: `.github/workflows/ci.yml`

```yaml
name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: "3.13"}
      - run: pip install -r requirements.txt -r requirements-dev.txt
      - run: ruff check .
      - run: python manage.py check
      - run: python manage.py test
```

محلياً:

```powershell
ruff check .
python manage.py check
python manage.py test
```

## 4. الأسرار والبيئة

- لا كلمات مرور ولا مفاتيح في Git.
- `SECRET_KEY` وبيانات PostgreSQL عبر متغيرات بيئة (`DJANGO_SECRET_KEY`, `DB_*`).
- `.env` مستثنى في `.gitignore`، ويوجد `.env.example` (اختياري) يوضح الأسماء فقط.
- `db.sqlite3` مستثنى؛ تُنشأ قاعدة البيانات من `migrate` + `seed_demo`.

## 5. قاعدة المراجعة (Definition of Done)

- [ ] المتطلب المرقوم منفذ في `services.py` ومربوط بالواجهة.
- [ ] الصلاحية مطبقة بـ `perm_required`.
- [ ] العملية المركبة داخل `transaction.atomic`.
- [ ] اختبار آلي للمسار الناجح والفاشل.
- [ ] `ruff check .` و`manage.py check` و`manage.py test` نظيفة.
- [ ] تحديث `docs/modules/<unit>.md` وعقد التكامل عند تغيير أي دالة عامة.
- [ ] لا تعديل مباشر على جداول وحدة أخرى.

## 6. تجهيز نسخة جديدة

أي شخص جديد يستطيع تشغيل النظام باتباع `README.md`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

## 7. حالة المستودع في بيئة التسليم

المجلد الحالي ليس مستودع Git مهيأً بعد. ملف `.gitignore` وقواعد العمل جاهزة، وللتهيئة:

```powershell
git init
git add .
git commit -m "Initial ERP implementation"
git branch -M main
```

ثم يُنشأ المستودع البعيد وتُضاف قواعد الحماية والفحص أعلاه.
