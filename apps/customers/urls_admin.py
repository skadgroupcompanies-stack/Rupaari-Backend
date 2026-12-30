"""Admin REST routes for customer management & DPDP compliance."""

from django.urls import path

from apps.customers.views_admin import (
    admin_customer_consent_view,
    admin_customer_detail_view,
    admin_customer_erase_view,
    admin_customer_export_view,
    admin_customer_note_view,
    admin_customers_view,
)

urlpatterns = [
    path("customers", admin_customers_view, name="admin-api-customers"),
    path("customers/<str:cust_id>", admin_customer_detail_view, name="admin-api-customer-detail"),
    path(
        "customers/<str:cust_id>/notes",
        admin_customer_note_view,
        name="admin-api-customer-note",
    ),
    path(
        "customers/<str:cust_id>/consent",
        admin_customer_consent_view,
        name="admin-api-customer-consent",
    ),
    path(
        "customers/<str:cust_id>/export",
        admin_customer_export_view,
        name="admin-api-customer-export",
    ),
    path(
        "customers/<str:cust_id>/erase",
        admin_customer_erase_view,
        name="admin-api-customer-erase",
    ),
]
