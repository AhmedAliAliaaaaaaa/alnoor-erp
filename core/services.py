from .models import AuditLog, CompanySettings, DocumentSequence


def next_doc(doc_type, prefix_attr=None, prefix=None):
    company = CompanySettings.get()
    if prefix is None and prefix_attr:
        prefix = getattr(company, prefix_attr)
    return DocumentSequence.next_number_for(doc_type, prefix or "")


def audit(user, action, obj=None, details="", request=None):
    ip = None
    if request is not None:
        ip = request.META.get("REMOTE_ADDR")
    AuditLog.objects.create(
        user=user if getattr(user, "is_authenticated", False) else None,
        action=action,
        model_name=obj.__class__.__name__ if obj is not None else "",
        object_id=str(getattr(obj, "pk", "") or ""),
        details=details,
        ip_address=ip,
    )
