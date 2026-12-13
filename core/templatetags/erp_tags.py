from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


@register.filter
def can(user, code):
    try:
        module, action = code.split(".")
    except ValueError:
        return False
    return user.is_authenticated and user.can(module, action)


@register.filter
def money(value):
    try:
        value = Decimal(value or 0)
    except (InvalidOperation, TypeError):
        value = Decimal("0")
    return f"{value:,.2f}"


@register.filter
def qty(value):
    try:
        value = Decimal(value or 0)
    except (InvalidOperation, TypeError):
        value = Decimal("0")
    if value == value.to_integral_value():
        return f"{value:,.0f}"
    return f"{value:,.2f}"


@register.filter
def pct(value):
    try:
        return f"{Decimal(value or 0):,.2f}%"
    except (InvalidOperation, TypeError):
        return "0.00%"


@register.filter
def status_badge(value):
    mapping = {
        "draft": "muted",
        "sent": "info",
        "accepted": "success",
        "rejected": "danger",
        "expired": "muted",
        "confirmed": "info",
        "partially_delivered": "warning",
        "delivered": "success",
        "cancelled": "danger",
        "pending": "warning",
        "approved": "info",
        "partial": "warning",
        "received": "success",
        "unpaid": "warning",
        "paid": "success",
        "void": "danger",
        "posted": "success",
        "review": "info",
        "planned": "muted",
        "in_progress": "warning",
        "completed": "success",
        "on_hold": "warning",
    }
    return mapping.get(value, "muted")


@register.filter
def status_label(value):
    labels = {
        "draft": "مسودة",
        "sent": "مرسل",
        "accepted": "مقبول",
        "rejected": "مرفوض",
        "expired": "منتهي",
        "confirmed": "مؤكد",
        "partially_delivered": "تسليم جزئي",
        "delivered": "مسلّم",
        "cancelled": "ملغى",
        "pending": "بانتظار الاعتماد",
        "approved": "معتمد",
        "partial": "مستلم جزئياً",
        "received": "مستلم",
        "unpaid": "غير مدفوعة",
        "paid": "مدفوعة",
        "void": "ملغاة",
        "posted": "مرحّل",
        "review": "مراجعة",
        "planned": "مخطط",
        "in_progress": "قيد التنفيذ",
        "completed": "مكتمل",
        "on_hold": "معلّق",
        "active": "نشط",
        "inactive": "موقوف",
    }
    return labels.get(value, value)


@register.filter
def get_item(dictionary, key):
    if not dictionary:
        return None
    return dictionary.get(key)


@register.simple_tag(takes_context=True)
def querystring(context, **kwargs):
    request = context["request"]
    params = request.GET.copy()
    for key, value in kwargs.items():
        if value in (None, ""):
            params.pop(key, None)
        else:
            params[key] = value
    return "?" + params.urlencode() if params else "?"
