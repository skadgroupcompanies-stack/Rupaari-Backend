"""Admin REST routes for site content overrides & media uploads."""

from django.urls import path

from apps.content.views import admin_site_content_view, admin_site_media_upload_view

urlpatterns = [
    path("site", admin_site_content_view, name="admin-api-site-content"),
    path("site/media", admin_site_media_upload_view, name="admin-api-site-media"),
]
