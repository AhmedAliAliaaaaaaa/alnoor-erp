from django.contrib import admin
from django.urls import include, path

from reports import views as reports_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", reports_views.dashboard, name="dashboard"),
    path("core/", include("core.urls")),
    path("sales/", include("sales.urls")),
    path("purchases/", include("purchases.urls")),
    path("inventory/", include("inventory.urls")),
    path("accounting/", include("accounting.urls")),
    path("hr/", include("hr.urls")),
    path("production/", include("production.urls")),
    path("reports/", include("reports.urls")),
]
