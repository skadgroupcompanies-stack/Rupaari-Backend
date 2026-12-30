"""Custom back-office admin APIs for staff."""

import secrets
from datetime import timedelta

from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.accounts.roles import FULFILMENT_ROLES, staff_role
from apps.orders.models import Order, OrderStatus
from apps.orders.services import transition_order_status
from apps.reports.services import export_sales_csv, get_dashboard_summary, get_date_range_report
from apps.shipping.models import ShipmentStatus
from apps.shipping.services import create_order_shipment


class IsStaffUser(permissions.BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_staff)


@api_view(["GET"])
@permission_classes([IsStaffUser])
def admin_dashboard_view(request):
    """GET /api/v1/admin/dashboard"""
    metrics = get_dashboard_summary()
    return Response(metrics)


def _parse_range(request):
    today = timezone.localdate()
    raw_from = request.query_params.get("from", "")
    raw_to = request.query_params.get("to", "")
    start = parse_date(raw_from) or (today - timedelta(days=29))
    end = parse_date(raw_to) or today
    if start > end:
        start, end = end, start
    return start, end


@api_view(["GET"])
@permission_classes([IsStaffUser])
def admin_reports_view(request):
    """GET /api/v1/admin/reports?from=YYYY-MM-DD&to=YYYY-MM-DD"""
    if staff_role(request.user) not in ("owner", "manager", "finance"):
        return Response(
            {"message": "Only Owner, Manager or Finance can view reports."},
            status=status.HTTP_403_FORBIDDEN,
        )
    start, end = _parse_range(request)
    return Response(get_date_range_report(start, end))


@api_view(["GET"])
@permission_classes([IsStaffUser])
def admin_reports_export_view(request):
    """GET /api/v1/admin/reports/export?from=YYYY-MM-DD&to=YYYY-MM-DD"""
    if staff_role(request.user) not in ("owner", "manager", "finance"):
        return Response(
            {"message": "Only Owner, Manager or Finance can export reports."},
            status=status.HTTP_403_FORBIDDEN,
        )
    start, end = _parse_range(request)
    csv_data = export_sales_csv(start, end)
    resp = HttpResponse(csv_data, content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="sales-{start}_to_{end}.csv"'
    return resp


@api_view(["POST"])
@permission_classes([IsStaffUser])
def admin_bulk_shipments_view(request):
    """POST /api/v1/admin/shipments/bulk
    Generates AWBs and shipping labels for orders currently in PACKED state and marks them shipped.
    """
    if staff_role(request.user) not in FULFILMENT_ROLES:
        return Response(
            {"message": "Only Owner, Manager or Operations can create shipments."},
            status=status.HTTP_403_FORBIDDEN,
        )
    courier = str(request.data.get("courier") or "").strip()
    order_ids = request.data.get("order_ids")
    if order_ids:
        packed_orders = Order.objects.filter(id__in=order_ids, status=OrderStatus.PACKED)
    else:
        packed_orders = Order.objects.filter(status=OrderStatus.PACKED)

    created_shipments = []
    for order in packed_orders:
        shipment = create_order_shipment(order, actor=request.user)
        if courier:
            shipment.courier = courier
        shipment.status = ShipmentStatus.IN_TRANSIT
        shipment.pickup_at = timezone.now()
        shipment.save(update_fields=["courier", "status", "pickup_at", "updated_at"])
        transition_order_status(
            order=order,
            to_status=OrderStatus.SHIPPED,
            actor_type="staff",
            actor=request.user.display_name,
            payload={"courier": shipment.courier, "tracking": shipment.awb},
        )
        created_shipments.append(
            {
                "order_id": str(order.id),
                "order_no": order.order_no,
                "awb": shipment.awb,
                "courier": shipment.courier,
            }
        )

    return Response(
        {
            "status": "success",
            "count": len(created_shipments),
            "shipments": created_shipments,
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsStaffUser])
def admin_signed_upload_view(request):
    """POST /api/v1/admin/media/signed-upload
    Returns signed S3 upload parameters or local upload URL.
    """
    file_name = request.data.get("file_name", "saree_image.jpg")
    request.data.get("content_type", "image/jpeg")

    unique_key = f"catalog/uploads/{secrets.token_hex(8)}_{file_name}"
    # In local development or S3
    return Response(
        {
            "upload_url": f"/media/{unique_key}",
            "file_key": unique_key,
            "fields": {},
        }
    )
