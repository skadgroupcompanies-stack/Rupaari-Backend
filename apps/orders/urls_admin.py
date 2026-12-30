"""Admin REST routes for Orders & Shipments."""

from django.urls import path

from apps.orders.views_admin import (
    admin_order_address_view,
    admin_order_cancel_view,
    admin_order_deliver_view,
    admin_order_detail_view,
    admin_order_note_view,
    admin_order_out_for_delivery_view,
    admin_order_pack_view,
    admin_order_refund_view,
    admin_order_ship_view,
    admin_orders_view,
    admin_shipments_view,
)

urlpatterns = [
    path("orders", admin_orders_view, name="admin-api-orders"),
    path("orders/<str:order_ref>", admin_order_detail_view, name="admin-api-order-detail"),
    path("orders/<str:order_ref>/pack", admin_order_pack_view, name="admin-api-order-pack"),
    path("orders/<str:order_ref>/ship", admin_order_ship_view, name="admin-api-order-ship"),
    path(
        "orders/<str:order_ref>/out-for-delivery",
        admin_order_out_for_delivery_view,
        name="admin-api-order-ofd",
    ),
    path(
        "orders/<str:order_ref>/deliver",
        admin_order_deliver_view,
        name="admin-api-order-deliver",
    ),
    path(
        "orders/<str:order_ref>/cancel",
        admin_order_cancel_view,
        name="admin-api-order-cancel",
    ),
    path(
        "orders/<str:order_ref>/refund",
        admin_order_refund_view,
        name="admin-api-order-refund",
    ),
    path(
        "orders/<str:order_ref>/address",
        admin_order_address_view,
        name="admin-api-order-address",
    ),
    path("orders/<str:order_ref>/notes", admin_order_note_view, name="admin-api-order-note"),
    path("shipments", admin_shipments_view, name="admin-api-shipments"),
]
