from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("products/", views.product_list, name="product_list"),
    path("products/new/", views.product_create, name="product_create"),
    path("products/<int:pk>/edit/", views.product_edit, name="product_edit"),
    path("products/<int:pk>/card/", views.product_card, name="product_card"),
    path("categories/", views.category_list, name="category_list"),
    path("categories/<int:pk>/edit/", views.category_edit, name="category_edit"),
    path("warehouses/", views.warehouse_list, name="warehouse_list"),
    path("warehouses/<int:pk>/edit/", views.warehouse_edit, name="warehouse_edit"),
    path("stock/", views.stock_levels, name="stock_levels"),
    path("stock/low/", views.low_stock, name="low_stock"),
    path("stock/valuation/", views.valuation, name="valuation"),
    path("movements/", views.movement_list, name="movement_list"),
    path("movements/transfer/", views.transfer_create, name="transfer_create"),
    path("movements/adjustment/", views.adjustment_create, name="adjustment_create"),
]
