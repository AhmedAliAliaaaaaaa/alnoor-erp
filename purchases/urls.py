from django.urls import path

from . import views

app_name = "purchases"

urlpatterns = [
    path("suppliers/", views.supplier_list, name="supplier_list"),
    path("suppliers/new/", views.supplier_create, name="supplier_create"),
    path("suppliers/<int:pk>/", views.supplier_detail, name="supplier_detail"),
    path("suppliers/<int:pk>/edit/", views.supplier_edit, name="supplier_edit"),
    path("orders/", views.po_list, name="po_list"),
    path("orders/new/", views.po_create, name="po_create"),
    path("orders/<int:pk>/", views.po_detail, name="po_detail"),
    path("orders/<int:pk>/submit/", views.po_submit, name="po_submit"),
    path("orders/<int:pk>/approve/", views.po_approve, name="po_approve"),
    path("orders/<int:pk>/cancel/", views.po_cancel, name="po_cancel"),
    path("orders/<int:pk>/receive/", views.po_receive, name="po_receive"),
    path("orders/<int:pk>/bill/", views.po_bill, name="po_bill"),
    path("bills/", views.bill_list, name="bill_list"),
    path("bills/<int:pk>/", views.bill_detail, name="bill_detail"),
    path("reorder/", views.reorder, name="reorder"),
]
