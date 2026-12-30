"""Views for Customer Orders, History, Cancellation, and Tracking."""

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.orders.models import Order, OrderStatus
from apps.orders.serializers import OrderDetailSerializer, OrderListSerializer
from apps.orders.services import transition_order_status


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def order_list_view(request):
    """GET /api/v1/orders
    Lists authenticated customer orders with prefetching.
    """
    orders = (
        Order.objects.filter(user=request.user)
        .prefetch_related("items__variant__product", "returns__item", "events")
        .order_by("-created_at")
    )
    if request.query_params.get("expand") == "1":
        # full order cards (items, address, totals) for the storefront's My orders
        return Response(OrderDetailSerializer(orders, many=True).data)
    return Response(OrderListSerializer(orders, many=True).data)


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def order_detail_view(request, order_id):
    """GET /api/v1/orders/{id}
    Retrieves order detail with full timeline and item snapshots (IsOwner protected).
    """
    order = get_object_or_404(Order, id=order_id, user=request.user)
    return Response(OrderDetailSerializer(order).data)


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
def order_cancel_view(request, order_id):
    """POST /api/v1/orders/{id}/cancel
    Allows customer cancellation prior to packing.
    """
    order = get_object_or_404(Order, id=order_id, user=request.user)
    reason = request.data.get("reason", "Cancelled by customer")

    # If already packed, only staff can cancel
    if order.status not in (OrderStatus.DRAFT, OrderStatus.PENDING_PAYMENT, OrderStatus.CONFIRMED):
        return Response(
            {
                "code": "cannot_cancel",
                "message": f"Order cannot be cancelled in '{order.get_status_display()}' state. Please contact customer care.",
                "details": None,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    transition_order_status(
        order=order,
        to_status=OrderStatus.CANCELLED,
        actor_type="customer",
        actor=request.user.phone or request.user.email or str(request.user.id),
        payload={"reason": reason},
    )
    return Response({"status": "cancelled", "order_no": order.order_no})


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def order_invoice_view(request, order_id):
    """GET /api/v1/orders/{id}/invoice
    Downloads GST tax invoice PDF.
    """
    order = get_object_or_404(Order, id=order_id, user=request.user)
    invoice = getattr(order, "invoice", None)
    if not invoice:
        from apps.orders.services import generate_invoice_for_order

        invoice = generate_invoice_for_order(order)

    # In production with WeasyPrint / S3, return file
    # Or generate a clean HTML/PDF response with escaped dynamic fields
    from django.utils.html import escape

    customer_name = escape(str((order.shipping_address or {}).get("name") or ""))
    customer_phone = escape(
        str(order.guest_phone or (order.user.phone if order.user and order.user.phone else ""))
    )
    html_content = f"""
    <html>
      <head><title>Invoice {escape(invoice.invoice_number)}</title></head>
      <body style="font-family: serif; padding: 40px; color: #2B2B2B;">
        <h1 style="color: #5A1520;">RUPAARI</h1>
        <p><em>Rediscover Yourself — Premium South Indian Silk Sarees</em></p>
        <hr style="border: 1px solid #B08A4E;"/>
        <h3>TAX INVOICE: {escape(invoice.invoice_number)}</h3>
        <p>Order No: {escape(order.order_no)} | Date: {invoice.issued_at.strftime("%d-%m-%Y")}</p>
        <p>Customer: {customer_name} ({customer_phone})</p>
        <p>Total Paid: ₹{order.total / 100:,.2f}</p>
      </body>
    </html>
    """
    return HttpResponse(html_content, content_type="text/html")


def _normalize_phone_digits(value: str) -> str:
    return "".join(ch for ch in (value or "") if ch.isdigit())


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def order_track_view(request):
    """GET /api/v1/orders/track?order_no=&phone_or_email=
    Allows guest tracking without password login (exact phone/email match required).
    """
    order_no = request.query_params.get("order_no", "").strip()
    identifier = request.query_params.get("phone_or_email", "").strip()

    if not order_no or not identifier:
        return Response(
            {
                "code": "missing_params",
                "message": "order_no and phone_or_email query parameters are required.",
                "details": None,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    order = (
        Order.objects.filter(order_no=order_no)
        .prefetch_related("items__variant__product", "returns__item", "events", "shipments")
        .first()
    )

    if not order:
        return Response(
            {"code": "not_found", "message": "Order not found.", "details": None},
            status=status.HTTP_404_NOT_FOUND,
        )

    # Verify exact phone match (last 10 digits, min 10 digits required) or exact email match
    id_digits = _normalize_phone_digits(identifier)
    order_phones = [
        order.guest_phone or "",
        (order.user.phone or "") if order.user else "",
        (order.shipping_address or {}).get("phone", ""),
    ]
    matches_phone = False
    if len(id_digits) >= 10:
        id_last10 = id_digits[-10:]
        for ph in order_phones:
            ph_digits = _normalize_phone_digits(ph)
            if len(ph_digits) >= 10 and ph_digits[-10:] == id_last10:
                matches_phone = True
                break

    matches_email = (
        (order.guest_email and identifier.lower() == order.guest_email.lower())
        or (order.user and order.user.email and identifier.lower() == order.user.email.lower())
        or (
            order.shipping_address
            and identifier.lower() == (order.shipping_address.get("email") or "").lower()
        )
    )

    if not (matches_phone or matches_email):
        return Response(
            {
                "code": "unauthorized",
                "message": "Verification failed for this order number.",
                "details": None,
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    return Response(OrderDetailSerializer(order).data)
