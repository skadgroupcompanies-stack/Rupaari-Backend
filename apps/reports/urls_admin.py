"""URL patterns for back-office admin custom endpoints."""

from django.urls import path

from apps.reports.views_admin import (
    admin_bulk_shipments_view,
    admin_dashboard_view,
    admin_reports_export_view,
    admin_reports_view,
    admin_signed_upload_view,
)

urlpatterns = [
    path("dashboard", admin_dashboard_view, name="admin-api-dashboard"),
    path("reports", admin_reports_view, name="admin-api-reports"),
    path("reports/export", admin_reports_export_view, name="admin-api-reports-export"),
    path("shipments/bulk", admin_bulk_shipments_view, name="admin-api-shipments-bulk"),
    path("media/signed-upload", admin_signed_upload_view, name="admin-api-media-signed-upload"),
]
