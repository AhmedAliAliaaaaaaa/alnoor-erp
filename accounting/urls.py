from django.urls import path

from . import views

app_name = "accounting"

urlpatterns = [
    path("accounts/", views.account_list, name="account_list"),
    path("accounts/new/", views.account_create, name="account_create"),
    path("accounts/<int:pk>/edit/", views.account_edit, name="account_edit"),
    path("entries/", views.entry_list, name="entry_list"),
    path("entries/new/", views.entry_create, name="entry_create"),
    path("entries/<int:pk>/", views.entry_detail, name="entry_detail"),
    path("entries/<int:pk>/reverse/", views.entry_reverse, name="entry_reverse"),
    path("payments/", views.payment_list, name="payment_list"),
    path("payments/new/", views.payment_create, name="payment_create"),
    path("payments/<int:pk>/", views.payment_detail, name="payment_detail"),
    path("ledger/", views.ledger, name="ledger"),
    path("trial-balance/", views.trial_balance_view, name="trial_balance"),
    path("income-statement/", views.income_statement_view, name="income_statement"),
    path("aging/", views.aging, name="aging"),
    path("balance-sheet/", views.balance_sheet, name="balance_sheet"),
]
