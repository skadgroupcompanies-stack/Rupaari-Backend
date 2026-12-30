"""Back-office customer management & DPDP APIs."""

import uuid

from django.db.models import Prefetch
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.accounts.models import User
from apps.accounts.roles import CUSTOMER_ROLES, roles_permission
from apps.core.models import AuditLog
from apps.customers.models import Address, ConsentRecord
from apps.customers.services import anonymize_customer, export_customer_data
from apps.orders.models import Order, OrderStatus
from apps.orders.serializers import OrderDetailSerializer

CanManageCustomers = roles_permission(*CUSTOMER_ROLES)
CanExportCustomer = roles_permission("owner", "support")
CanEraseCustomer = roles_permission("owner")


def _customer_country(user: User, orders: list[Order]) -> str:
    default_addr = next((a for a in user.addresses.all() if a.is_default), None)
    if default_addr and default_addr.country:
        return default_addr.country
    first_addr = next(iter(user.addresses.all()), None)
    if first_addr and first_addr.country:
        return first_addr.country
    return "India" if orders else "India"


def _customer_row(user: User, notes_map=None) -> dict:
    orders = [
        o
        for o in user.orders.all()
        if o.status not in (OrderStatus.DRAFT, OrderStatus.EXPIRED, OrderStatus.PAYMENT_FAILED)
    ]
    live_orders = [o for o in orders if o.status != OrderStatus.CANCELLED]
    spent = sum(o.total for o in live_orders)
    last_order = max((o.placed_at or o.created_at for o in orders), default=None)
    consents = list(user.consent_records.all())
    email_consent = user.marketing_consent
    sms_consent = any(c.purpose == "marketing_sms" and c.granted for c in consents)
    whatsapp_consent = any(c.purpose == "marketing_whatsapp" and c.granted for c in consents)
    for c in reversed(consents):
        if c.purpose == "marketing_email":
            email_consent = c.granted
        elif c.purpose == "marketing_sms":
            sms_consent = c.granted
        elif c.purpose == "marketing_whatsapp":
            whatsapp_consent = c.granted

    return {
        "id": str(user.id),
        "name": user.display_name,
        "email": user.email or "",
        "phone": user.phone or "",
        "contact": user.email or user.phone or "",
        "country": _customer_country(user, orders),
        "orders_count": len(orders),
        "spent_paise": spent,
        "last_order_at": last_order,
        "consent": {
            "email": email_consent,
            "sms": sms_consent,
            "whatsapp": whatsapp_consent,
            "at": user.consent_at,
        },
        "notes": notes_map if notes_map is not None else [],
        "created_at": user.created_at,
    }


def _find_customer(cust_id: str) -> User:
    try:
        uid = uuid.UUID(str(cust_id))
        user = User.objects.filter(pk=uid, is_staff=False).first()
    except ValueError:
        key = str(cust_id).strip()
        user = (
            User.objects.filter(email__iexact=key, is_staff=False).first()
            or User.objects.filter(phone=key, is_staff=False).first()
        )
    if not user:
        raise NotFound("Customer not found.")
    return user


def _customer_notes(user: User) -> list[dict]:
    logs = AuditLog.objects.filter(
        model="customers.User",
        object_id=str(user.id),
        action="customer_note",
    ).select_related("actor")
    out = []
    for entry in logs:
        after = entry.after if isinstance(entry.after, dict) else {}
        out.append(
            {
                "at": entry.created_at,
                "by": after.get("by") or (entry.actor.display_name if entry.actor else "Staff"),
                "text": after.get("text", ""),
            }
        )
    return out


def _serialize_customer_detail(user: User) -> dict:
    user = (
        User.objects.filter(pk=user.pk)
        .prefetch_related(
            "addresses",
            "consent_records",
            Prefetch(
                "orders",
                queryset=Order.objects.exclude(
                    status__in=[
                        OrderStatus.DRAFT,
                        OrderStatus.EXPIRED,
                        OrderStatus.PAYMENT_FAILED,
                    ]
                )
                .prefetch_related("items__variant__product", "events", "returns__item")
                .order_by("-created_at"),
            ),
        )
        .first()
    )
    row = _customer_row(user, notes_map=_customer_notes(user))
    row["addresses"] = [
        {
            "id": str(a.id),
            "name": a.name,
            "phone": a.phone,
            "line1": a.line1,
            "line2": a.line2,
            "city": a.city,
            "state": a.state,
            "pincode": a.pincode,
            "country": a.country,
            "type": a.type,
            "is_default": a.is_default,
        }
        for a in Address.objects.filter(user=user)
    ]
    row["orders"] = OrderDetailSerializer(list(user.orders.all()), many=True).data
    return row


@api_view(["GET"])
@permission_classes([CanManageCustomers])
def admin_customers_view(request):
    """GET /api/v1/admin/customers"""
    qs = (
        User.objects.filter(is_staff=False)
        .exclude(email__endswith="@erased.invalid")
        .prefetch_related("addresses", "consent_records", "orders")
        .order_by("-created_at")
    )
    if q := request.query_params.get("q", "").strip():
        qs = (
            qs.filter(full_name__icontains=q)
            | qs.filter(email__icontains=q)
            | qs.filter(phone__icontains=q)
        )
    return Response([_customer_row(u) for u in qs])


@api_view(["GET"])
@permission_classes([CanManageCustomers])
def admin_customer_detail_view(request, cust_id: str):
    """GET /api/v1/admin/customers/{id}"""
    user = _find_customer(cust_id)
    return Response(_serialize_customer_detail(user))


@api_view(["POST"])
@permission_classes([CanManageCustomers])
def admin_customer_note_view(request, cust_id: str):
    """POST /api/v1/admin/customers/{id}/notes"""
    user = _find_customer(cust_id)
    text = str(request.data.get("text") or "").strip()
    if not text:
        raise ValidationError({"text": "Enter a note."})
    AuditLog.objects.create(
        actor=request.user,
        action="customer_note",
        model="customers.User",
        object_id=str(user.id),
        after={"text": text[:2000], "by": request.user.display_name},
    )
    return Response(_serialize_customer_detail(user), status=status.HTTP_201_CREATED)


@api_view(["PATCH"])
@permission_classes([CanManageCustomers])
def admin_customer_consent_view(request, cust_id: str):
    """PATCH /api/v1/admin/customers/{id}/consent"""
    user = _find_customer(cust_id)
    channel = str(request.data.get("channel") or "").strip().lower()
    if channel not in ("email", "sms", "whatsapp"):
        raise ValidationError({"channel": "Channel must be email, sms, or whatsapp."})
    granted = bool(request.data.get("granted"))
    purpose = f"marketing_{channel}"
    ConsentRecord.objects.create(
        user=user,
        purpose=purpose,
        granted=granted,
        source="admin",
    )
    if channel == "email":
        user.marketing_consent = granted
        user.consent_at = timezone.now()
        user.save(update_fields=["marketing_consent", "consent_at", "updated_at"])
    return Response(_serialize_customer_detail(user))


@api_view(["GET"])
@permission_classes([CanExportCustomer])
def admin_customer_export_view(request, cust_id: str):
    """GET /api/v1/admin/customers/{id}/export"""
    user = _find_customer(cust_id)
    payload = export_customer_data(user)
    payload["staff_notes"] = _customer_notes(user)
    return Response(payload)


@api_view(["POST"])
@permission_classes([CanEraseCustomer])
def admin_customer_erase_view(request, cust_id: str):
    """POST /api/v1/admin/customers/{id}/erase — Owner-only DPDP anonymization."""
    user = _find_customer(cust_id)
    anonymize_customer(user)
    Order.objects.filter(user=user).update(
        guest_email=user.email,
        guest_phone=user.phone,
        shipping_address={
            "name": "Erased customer",
            "line1": "",
            "line2": "",
            "city": "",
            "state": "",
            "pincode": "",
            "country": "India",
            "phone": "",
        },
        billing_address={},
    )
    AuditLog.objects.create(
        actor=request.user,
        action="dpdp_erased",
        model="customers.User",
        object_id=str(user.id),
        after={"by": request.user.display_name},
    )
    return Response({"status": "erased", "id": str(user.id)})
