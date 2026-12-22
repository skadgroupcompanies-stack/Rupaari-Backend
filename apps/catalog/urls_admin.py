"""Back-office catalogue routes, mounted under /api/v1/admin/."""

from django.urls import path

from apps.catalog.views_admin import (
    admin_collection_hero_view,
    admin_collection_view,
    admin_collections_view,
    admin_media_view,
    admin_product_media_view,
    admin_product_view,
    admin_products_view,
)

urlpatterns = [
    path("products", admin_products_view, name="admin-api-products"),
    path("products/<str:ref>", admin_product_view, name="admin-api-product"),
    path("products/<str:ref>/media", admin_product_media_view, name="admin-api-product-media"),
    path("collections", admin_collections_view, name="admin-api-collections"),
    path("collections/<str:ref>", admin_collection_view, name="admin-api-collection"),
    path(
        "collections/<str:ref>/hero", admin_collection_hero_view, name="admin-api-collection-hero"
    ),
    path("media/<uuid:media_id>", admin_media_view, name="admin-api-media"),
]
