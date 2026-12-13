from django.urls import path

from . import views

app_name = "hr"

urlpatterns = [
    path("employees/", views.employee_list, name="employee_list"),
    path("employees/new/", views.employee_create, name="employee_create"),
    path("employees/<int:pk>/", views.employee_detail, name="employee_detail"),
    path("employees/<int:pk>/edit/", views.employee_edit, name="employee_edit"),
    path("departments/", views.department_list, name="department_list"),
    path("leaves/", views.leave_list, name="leave_list"),
    path("leaves/new/", views.leave_create, name="leave_create"),
    path("leaves/<int:pk>/approve/", views.leave_decide, {"decision": "approve"}, name="leave_approve"),
    path("leaves/<int:pk>/reject/", views.leave_decide, {"decision": "reject"}, name="leave_reject"),
    path("payroll/", views.payroll_list, name="payroll_list"),
    path("payroll/new/", views.payroll_create, name="payroll_create"),
    path("payroll/<int:pk>/", views.payroll_detail, name="payroll_detail"),
    path("payroll/<int:pk>/submit/", views.payroll_submit, name="payroll_submit"),
    path("payroll/<int:pk>/approve/", views.payroll_approve, name="payroll_approve"),
    path("payroll/<int:pk>/post/", views.payroll_post, name="payroll_post"),
    path("payroll/<int:pk>/cancel/", views.payroll_cancel, name="payroll_cancel"),
    path("payslips/<int:pk>/print/", views.payslip_print, name="payslip_print"),
]
