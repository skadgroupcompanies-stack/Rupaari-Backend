"""Admin REST routes for Inventory & Stock Ledger."""

from django.urls import path

from apps.inventory.views_admin import admin_inventory_ledger_view, admin_inventory_move_view

urlpatterns = [
    path("inventory/ledger", admin_inventory_ledger_view, name="admin-api-inventory-ledger"),
    path("inventory/move", admin_inventory_move_view, name="admin-api-inventory-move"),
]
