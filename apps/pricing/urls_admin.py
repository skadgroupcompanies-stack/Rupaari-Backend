"""Admin pricing / coupons routes."""

from django.urls import path

from apps.pricing.views_admin import admin_coupon_detail_view, admin_coupons_view

urlpatterns = [
    path("coupons", admin_coupons_view, name="admin-api-coupons"),
    path("coupons/<uuid:coupon_id>", admin_coupon_detail_view, name="admin-api-coupon-detail"),
]
