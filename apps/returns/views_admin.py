"""Back-office Returns & Exchange review APIs."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.accounts.roles import ORDER_ROLES, roles_permission, staff_role
from apps.core.models import SiteSettings
from apps.orders.models import OrderEvent, OrderStatus
from apps.orders.services import transition_order_status
from apps.returns.models import InspectionResult, ReturnRequest, ReturnResolution, ReturnStatus
from apps.returns.services import approve_return, inspect_and_restock_return, resolve_return

CanManageReturns = roles_permission(*ORDER_ROLES)


def _serialize_admin_return(r: ReturnRequest) -> dict:
    o = r.order
    addr = o.shipping_address or {}
    item = r.item
    prod = item.variant.product if item.variant else None
    primary = None
    if prod:
        media = prod.media.filter(is_primary=True).first() or prod.media.first()
        primary = media.file.url if media and media.file else None

    events = list(o.events.all())
    approved_ev = next((e for e in events if e.to_status == OrderStatus.RETURN_APPROVED), None)
    picked_ev = next((e for e in events if e.type == "return_picked_up"), None)
    received_ev = next((e for e in events if e.type == "return_received"), None)
    delivered_ev = next((e for e in events if e.to_status == OrderStatus.DELIVERED), None)

    order_delivered_at = delivered_ev.created_at if delivered_ev else (o.placed_at or o.created_at)
    customer_contact = (
        (o.user.email if o.user and o.user.email else "")
        or o.guest_email
        or (o.user.phone if o.user and o.user.phone else "")
        or o.guest_phone
    )
    pickup_date = approved_ev.created_at + timedelta(days=2) if approved_ev else None

    return {
        "id": str(r.id),
        "return_no": f"RT-{o.order_no.split('-')[-1]}" if "-" in o.order_no else f"RT-{o.order_no}",
        "order_id": str(o.id),
        "order_no": o.order_no,
        "order_placed_at": o.placed_at or o.created_at,
        "order_delivered_at": order_delivered_at,
        "customer_id": str(o.user_id) if o.user_id else None,
        "customer_name": addr.get("name") or (o.user.display_name if o.user else "Customer"),
        "customer_contact": customer_contact,
        "city": addr.get("city", ""),
        "country": addr.get("country", "India"),
        "item": {
            "id": str(item.id),
            "product_id": str(prod.id) if prod else "",
            "product_slug": prod.slug if prod else "",
            "title": item.title_snapshot,
            "sku": item.sku,
            "color_name": item.variant.color_name if item.variant else "",
            "size": item.variant.size if item.variant else "",
            "qty": item.qty,
            "unit_price_paise": item.unit_price,
            "image": item.image_snapshot or primary,
        },
        "type": r.type,
        "desired_size": r.desired_size,
        "reason": r.reason_code,
        "details": r.notes,
        "photos": r.photos or [],
        "status": r.status,
        "inspection_result": r.inspection_result,
        "inspection_notes": r.inspection_notes,
        "resolution": r.resolution,
        "pickup_date": pickup_date,
        "picked_up_at": picked_ev.created_at if picked_ev else None,
        "received_at": received_ev.created_at if received_ev else r.inspected_at,
        "inspected_at": r.inspected_at,
        "resolved_at": r.resolved_at,
        "return_window_days": SiteSettings.get_settings().return_window_days,
        "created_at": r.created_at,
    }


def _get_return(return_id) -> ReturnRequest:
    r = (
        ReturnRequest.objects.select_related("order__user", "item__variant__product")
        .prefetch_related("order__events", "item__variant__product__media")
        .filter(pk=return_id)
        .first()
    )
    if not r:
        raise NotFound("Return request not found.")
    return r


@api_view(["GET"])
@permission_classes([CanManageReturns])
def admin_returns_view(request):
    """GET /api/v1/admin/returns"""
    qs = (
        ReturnRequest.objects.select_related("order__user", "item__variant__product")
        .prefetch_related("order__events", "item__variant__product__media")
        .order_by("-created_at")
    )
    if st := request.query_params.get("status"):
        qs = qs.filter(status=st)
    return Response([_serialize_admin_return(r) for r in qs])


@api_view(["GET"])
@permission_classes([CanManageReturns])
def admin_return_detail_view(request, return_id):
    """GET /api/v1/admin/returns/{id}"""
    return Response(_serialize_admin_return(_get_return(return_id)))


@api_view(["POST"])
@permission_classes([CanManageReturns])
def admin_return_approve_view(request, return_id):
    """POST /api/v1/admin/returns/{id}/approve"""
    r = _get_return(return_id)
    if r.status != ReturnStatus.REQUESTED:
        raise ValidationError({"status": "Return is not awaiting approval."})
    approve_return(r, actor=request.user)
    return Response(_serialize_admin_return(_get_return(return_id)))


@api_view(["POST"])
@permission_classes([CanManageReturns])
@transaction.atomic
def admin_return_reject_view(request, return_id):
    """POST /api/v1/admin/returns/{id}/reject"""
    r = _get_return(return_id)
    note = str(request.data.get("note") or "").strip()
    if not note:
        raise ValidationError({"note": "A rejection note is required."})
    if r.status != ReturnStatus.REQUESTED:
        raise ValidationError({"status": "Only requested returns can be rejected."})
    r.status = ReturnStatus.REJECTED
    r.inspection_notes = note[:2000]
    r.inspected_by = request.user
    r.inspected_at = timezone.now()
    r.save()
    if r.order.status == OrderStatus.RETURN_REQUESTED:
        transition_order_status(
            order=r.order,
            to_status=OrderStatus.RETURN_REJECTED,
            actor_type="staff",
            actor=request.user.display_name,
            payload={"return_id": str(r.id), "note": note},
        )
    return Response(_serialize_admin_return(_get_return(return_id)))


@api_view(["POST"])
@permission_classes([CanManageReturns])
def admin_return_pickup_view(request, return_id):
    """POST /api/v1/admin/returns/{id}/pickup"""
    r = _get_return(return_id)
    if r.status not in (ReturnStatus.APPROVED, ReturnStatus.PICKUP_SCHEDULED):
        raise ValidationError({"status": "Approve return before marking picked up."})
    r.status = ReturnStatus.IN_TRANSIT
    r.save(update_fields=["status", "updated_at"])
    OrderEvent.objects.create(
        order=r.order,
        type="return_picked_up",
        from_status=r.order.status,
        to_status=r.order.status,
        actor_type="staff",
        actor=request.user.display_name,
        payload={"return_id": str(r.id)},
    )
    return Response(_serialize_admin_return(_get_return(return_id)))


@api_view(["POST"])
@permission_classes([CanManageReturns])
def admin_return_receive_view(request, return_id):
    """POST /api/v1/admin/returns/{id}/receive"""
    r = _get_return(return_id)
    if r.status not in (ReturnStatus.IN_TRANSIT, ReturnStatus.APPROVED):
        raise ValidationError({"status": "Return must be picked up first."})
    r.status = ReturnStatus.RECEIVED
    r.save(update_fields=["status", "updated_at"])
    OrderEvent.objects.create(
        order=r.order,
        type="return_received",
        from_status=r.order.status,
        to_status=r.order.status,
        actor_type="staff",
        actor=request.user.display_name,
        payload={"return_id": str(r.id)},
    )
    return Response(_serialize_admin_return(_get_return(return_id)))


@api_view(["POST"])
@permission_classes([CanManageReturns])
@transaction.atomic
def admin_return_refund_view(request, return_id):
    """POST /api/v1/admin/returns/{id}/refund  { result: 'accepted'|'damaged', notes?: string }"""
    r = _get_return(return_id)
    amount = r.item.unit_price * r.item.qty
    if amount > 25_000_00 and staff_role(request.user) != "owner":
        raise PermissionDenied("Refunds above ₹25,000 require the Owner role.")
    result = str(request.data.get("result") or InspectionResult.ACCEPTED).strip().lower()
    if result not in (
        InspectionResult.ACCEPTED,
        InspectionResult.DAMAGED,
        InspectionResult.ALTERED,
    ):
        result = InspectionResult.ACCEPTED
    notes = str(request.data.get("notes") or "").strip()

    if r.status in (ReturnStatus.RECEIVED, ReturnStatus.IN_TRANSIT):
        inspect_and_restock_return(
            return_obj=r,
            result=result,
            notes=notes,
            actor=request.user,
        )
    if r.status != ReturnStatus.RESOLVED:
        resolve_return(
            return_obj=r, resolution=ReturnResolution.REFUND_ORIGINAL, actor=request.user
        )
        if r.order.status in (OrderStatus.RETURN_APPROVED, OrderStatus.RETURN_REQUESTED):
            try:
                transition_order_status(
                    order=r.order,
                    to_status=OrderStatus.CLOSED,
                    actor_type="staff",
                    actor=request.user.display_name,
                    payload={"return_id": str(r.id), "result": result, "notes": notes},
                )
            except Exception:
                pass
    return Response(_serialize_admin_return(_get_return(return_id)))
