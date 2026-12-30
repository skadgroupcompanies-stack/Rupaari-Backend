"""Public pricing / offers routes."""

from django.urls import path

from apps.pricing.views import coupon_validate_view, public_offers_active_view

urlpatterns = [
    path("offers/active", public_offers_active_view, name="public-offers-active"),
    path("coupons/validate", coupon_validate_view, name="coupon-validate"),
]
