# A2 — مخطط بنية النظام

## 1. نظرة عامة

مشروع Django واحد (`config`) يضم تطبيقاً مستقلاً لكل وحدة. طبقة مشتركة في `core` لتسجيل الدخول والصلاحيات والإعدادات والترقيم والتدقيق. منطق العمل كله في ملفات `services.py`، والـ `views.py` للعرض وتنسيق الطلبات فقط.

```mermaid
flowchart TB
    subgraph Client["المتصفح — واجهة عربية RTL"]
        UI["قوالب Django + CSS موحد"]
    end

    subgraph Project["مشروع Django واحد"]
        URLS["config/urls.py"]
        AUTH["core — المستخدمون والأدوار والصلاحيات"]
        INV["inventory — المخزون"]
        SAL["sales — المبيعات"]
        PUR["purchases — المشتريات"]
        ACC["accounting — المحاسبة"]
        HR["hr — الموارد البشرية"]
        PRD["production — الإنتاج"]
        REP["reports — اللوحة والتقارير"]
    end

    DB[("PostgreSQL — الإنتاج<br/>SQLite — التطوير")]
    UI --> URLS
    URLS --> AUTH
    URLS --> INV
    URLS --> SAL
    URLS --> PUR
    URLS --> ACC
    URLS --> HR
    URLS --> PRD
    URLS --> REP

    SAL -->|"المتاح وتسجيل التسليم"| INV
    PUR -->|"تسجيل الاستلام والمخزون المنخفض"| INV
    PRD -->|"استهلاك واستلام"| INV
    SAL -->|"ترحيل قيد"| ACC
    PUR -->|"ترحيل قيد"| ACC
    INV -->|"قيد التسوية"| ACC
    HR -->|"قيد الرواتب"| ACC
    PRD -->|"قيد التكلفة"| ACC
    ACC -->|"تحديث المدفوع"| SAL
    ACC -->|"تحديث المدفوع"| PUR
    SAL -->|"الترقيم والصلاحيات"| AUTH
    PUR -->|"الترقيم والصلاحيات"| AUTH
    ACC -->|"الترقيم والصلاحيات"| AUTH
    HR -->|"الترقيم والصلاحيات"| AUTH
    INV -->|"الترقيم والصلاحيات"| AUTH
    PRD -->|"الترقيم والصلاحيات"| AUTH
    REP -->|"قراءة فقط"| SAL
    REP -->|"قراءة فقط"| PUR
    REP -->|"قراءة فقط"| INV
    REP -->|"قراءة فقط"| ACC
    REP -->|"قراءة فقط"| HR
    REP -->|"قراءة فقط"| PRD
    Project --> DB
```

## 2. طبقات التطبيق

| الطبقة | الملفات | المسؤولية |
|---|---|---|
| العرض | `templates/`، `static/css/app.css` | واجهة عربية RTL موحدة، جداول، نماذج، طباعة |
| التوجيه | `urls.py` في كل تطبيق + `config/urls.py` | ربط المسارات بالعروض |
| العروض | `views.py` | قراءة الطلب، استدعاء الخدمات، تمرير السياق للقالب |
| النماذج | `models.py` | بنية البيانات والقيود والحالات |
| **منطق العمل** | **`services.py`** | **كل القواعد المحاسبية والمخزنية والاعتمادات** |
| النماذج والتحقق | `forms.py` | تحقق الإدخال ورسائل الخطأ العربية |
| الصلاحيات | `core/permissions.py` | دالة واحدة `perm_required` تُستخدم في كل الوحدات |
| البيانات المشتركة | `core/models.py` | مستخدم، دور، صلاحية، إعدادات، تسلسل، تدقيق |

### لماذا الخدمات وليس العروض؟

- إعادة استخدام نفس العملية من أكثر من نقطة (واجهة، اختبار، أمر إدارة، وحدة أخرى).
- ضمان `transaction.atomic` في مكان واحد.
- إمكانية اختبار قواعد العمل دون HTTP.
- منع الوحدة من تعديل جداول وحدة أخرى مباشرة.

## 3. اتجاهات الاعتماد

| الوحدة | تستدعي | يطلب منها |
|---|---|---|
| core | لا تستدعي أي وحدة | الجميع: الصلاحيات، الترقيم، الإعدادات، التدقيق |
| inventory | core، accounting (للتسويات) | sales، purchases، production |
| sales | core، inventory، accounting | accounting (تحديث المدفوع)، reports |
| purchases | core، inventory، accounting | accounting (تحديث المدفوع)، reports |
| accounting | core، sales، purchases (لتحديث المدفوع فقط) | الجميع (ترحيل القيد) |
| hr | core، accounting | reports |
| production | core، inventory، accounting | reports |
| reports | قراءة من كل الوحدات | لا يطلب منها شيء |

> استيراد `sales` و`purchases` داخل دوال `accounting` يتم وقت التنفيذ (import داخل الدالة) لكسر الاعتماد الدائري في الترحيلات، مع بقاء العقد واضحاً.

## 4. النشر

```
[متصفح] → [WSGI/ASGI: Django] → [PostgreSQL]
                     ↓
             [ملفات static عبر WhiteNoise أو خادم ويب]
```

- الإنتاج: `DJANGO_DEBUG=0`، `DJANGO_SECRET_KEY` من متغير بيئة، `DB_ENGINE=postgres`، `ALLOWED_HOSTS` محدد.
- التطوير: SQLite و`DEBUG=1` لتسهيل التشغيل من نسخة جديدة.
- لا توجد خدمات خارجية أو مفاتيح API.
