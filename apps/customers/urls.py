"""URL patterns for customer profile, addresses, wishlist, and DPDP."""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.customers.views import (
    AddressViewSet,
    data_export_view,
    delete_request_view,
    me_profile_view,
    wishlist_list_add_view,
    wishlist_remove_view,
)

router = DefaultRouter(trailing_slash=False)
router.register("addresses", AddressViewSet, basename="customer-address")

urlpatterns = [
    path("", me_profile_view, name="me-profile"),
    path("wishlist", wishlist_list_add_view, name="me-wishlist-list-add"),
    path("wishlist/<str:product_ref>", wishlist_remove_view, name="me-wishlist-remove"),
    path("data-export", data_export_view, name="me-data-export"),
    path("delete-request", delete_request_view, name="me-delete-request"),
    path("", include(router.urls)),
]
