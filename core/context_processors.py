from .models import CompanySettings


def erp(request):
    try:
        company = CompanySettings.get()
    except Exception:
        company = None
    return {"company": company}
