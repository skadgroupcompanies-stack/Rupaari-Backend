"""Back-office catalogue routes, mounted under /api/v1/admin/."""

from django.urls import path

from apps.catalog.views_admin import (
    admin_media_view,
    admin_product_media_view,
    admin_product_view,
    admin_products_view,
)

urlpatterns = [
    path("products", admin_products_view, name="admin-api-products"),
    path("products/<str:ref>", admin_product_view, name="admin-api-product"),
    path("products/<str:ref>/media", admin_product_media_view, name="admin-api-product-media"),
    path("media/<uuid:media_id>", admin_media_view, name="admin-api-media"),
]
