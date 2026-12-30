"""Admin REST routes for Return & Exchange review."""

from django.urls import path

from apps.returns.views_admin import (
    admin_return_approve_view,
    admin_return_detail_view,
    admin_return_pickup_view,
    admin_return_receive_view,
    admin_return_refund_view,
    admin_return_reject_view,
    admin_returns_view,
)

urlpatterns = [
    path("returns", admin_returns_view, name="admin-api-returns"),
    path("returns/<uuid:return_id>", admin_return_detail_view, name="admin-api-return-detail"),
    path(
        "returns/<uuid:return_id>/approve",
        admin_return_approve_view,
        name="admin-api-return-approve",
    ),
    path(
        "returns/<uuid:return_id>/reject",
        admin_return_reject_view,
        name="admin-api-return-reject",
    ),
    path(
        "returns/<uuid:return_id>/pickup",
        admin_return_pickup_view,
        name="admin-api-return-pickup",
    ),
    path(
        "returns/<uuid:return_id>/receive",
        admin_return_receive_view,
        name="admin-api-return-receive",
    ),
    path(
        "returns/<uuid:return_id>/refund",
        admin_return_refund_view,
        name="admin-api-return-refund",
    ),
]
