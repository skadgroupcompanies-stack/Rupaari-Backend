"""Admin REST routes for global store settings."""

from django.urls import path

from apps.core.views import admin_site_settings_view

urlpatterns = [
    path("settings", admin_site_settings_view, name="admin-api-settings"),
]
