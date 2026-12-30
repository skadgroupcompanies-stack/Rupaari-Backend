"""Back-office Orders & Fulfilment APIs."""

import uuid

from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.accounts.models import User
from apps.accounts.roles import FULFILMENT_ROLES, ORDER_ROLES, roles_permission, staff_role
from apps.catalog.models import Product, Variant
from apps.inventory.services import commit_sale, reserve_stock
from apps.orders.models import (
    FulfilmentStatus,
    Order,
    OrderEvent,
    OrderItem,
    OrderStatus,
    PaymentStatus,
)
from apps.orders.services import (
    _generate_order_number,
    generate_invoice_for_order,
    transition_order_status,
)
from apps.payments.models import PaymentRecordStatus
from apps.payments.services import initiate_order_refund
from apps.pricing.models import CouponRedemption
from apps.pricing.services import PriceCalculator
from apps.returns.serializers import ReturnRequestDetailSerializer
from apps.shipping.models import Shipment, ShipmentEvent, ShipmentStatus
from apps.shipping.services import create_order_shipment

CanManageOrders = roles_permission(*ORDER_ROLES)
CanFulfilOrders = roles_permission(*FULFILMENT_ROLES)

EXCLUDED_LIST_STATUSES = (OrderStatus.DRAFT, OrderStatus.EXPIRED, OrderStatus.PAYMENT_FAILED)


def _find_order(ref: str) -> Order:
    qs = Order.objects.select_related("user").prefetch_related(
        "items__variant__product__media",
        "events",
        "shipments",
        "returns__item",
    )
    try:
        obj = qs.filter(pk=uuid.UUID(str(ref))).first()
    except ValueError:
        obj = qs.filter(order_no__iexact=str(ref).strip()).first()
    if not obj:
        raise NotFound("Order not found.")
    return obj


def _serialize_admin_order(o: Order, coupon_map: dict[uuid.UUID, str] | None = None) -> dict:
    addr = o.shipping_address or {}
    events = list(o.events.all())
    shipments = list(o.shipments.all())
    shipment = shipments[0] if shipments else None

    delivered_ev = next((e for e in events if e.to_status == OrderStatus.DELIVERED), None)
    shipped_ev = next((e for e in events if e.to_status == OrderStatus.SHIPPED), None)
    staff_notes = [
        {
            "at": e.created_at,
            "by": e.actor or "Staff",
            "text": (e.payload or {}).get("text", ""),
        }
        for e in sorted(events, key=lambda ev: ev.created_at, reverse=True)
        if e.type == "staff_note" and (e.payload or {}).get("text")
    ]

    email = (o.user.email if o.user and o.user.email else "") or o.guest_email or ""
    phone = (o.user.phone if o.user and o.user.phone else "") or o.guest_phone or ""

    if coupon_map is not None:
        coupon_code = coupon_map.get(o.id, "")
    else:
        red = CouponRedemption.objects.filter(order_id=o.id).select_related("coupon").first()
        coupon_code = red.coupon.code if red else ""

    items_out = []
    for it in o.items.all():
        prod = it.variant.product if it.variant else None
        primary = None
        if prod:
            m = prod.media.filter(is_primary=True).first() or prod.media.first()
            primary = m.file.url if m and m.file else None
        items_out.append(
            {
                "id": str(it.id),
                "variant": str(it.variant_id),
                "product_id": str(prod.id) if prod else "",
                "product_slug": prod.slug if prod else "",
                "title_snapshot": it.title_snapshot,
                "sku": it.sku,
                "qty": it.qty,
                "unit_price": it.unit_price,
                "color_name": it.variant.color_name if it.variant else "",
                "size": it.variant.size if it.variant else "",
                "stock_model": prod.stock_model if prod else "one_of_one",
                "image_snapshot": it.image_snapshot or primary,
                "gift_wrap": it.gift_wrap,
                "gift_message": it.gift_message,
            }
        )

    payment_method = "cod" if o.payment_status.startswith("cod") else "upi"
    return {
        "id": str(o.id),
        "order_no": o.order_no,
        "customer_id": str(o.user_id) if o.user_id else None,
        "customer_name": addr.get("name") or (o.user.display_name if o.user else ""),
        "customer_email": email,
        "customer_phone": phone,
        "customer_contact": email or phone,
        "status": o.status,
        "payment_status": o.payment_status,
        "payment_method": payment_method,
        "fulfilment_status": o.fulfilment_status,
        "subtotal": o.subtotal,
        "discount": o.discount,
        "shipping": o.shipping,
        "cod_fee": o.cod_fee,
        "tax": o.tax,
        "total": o.total,
        "coupon_code": coupon_code,
        "shipping_address": addr,
        "billing_address": o.billing_address,
        "gift_wrap": o.gift_wrap,
        "notes": o.notes,
        "staff_notes": staff_notes,
        "cancelled_at": o.cancelled_at,
        "cancellation_reason": o.cancellation_reason,
        "placed_at": o.placed_at,
        "created_at": o.created_at,
        "delivered_at": (shipment.delivered_at if shipment and shipment.delivered_at else None)
        or (delivered_ev.created_at if delivered_ev else None),
        "invoice_number": o.invoice.invoice_number if hasattr(o, "invoice") else None,
        "shipment": (
            {
                "id": str(shipment.id),
                "courier": shipment.courier,
                "awb": shipment.awb,
                "status": shipment.status,
                "shipped_at": (shipped_ev.created_at if shipped_ev else shipment.created_at),
                "delivered_at": shipment.delivered_at,
            }
            if shipment
            else None
        ),
        "items": items_out,
        "events": [
            {
                "id": str(ev.id),
                "type": ev.type,
                "from_status": ev.from_status,
                "to_status": ev.to_status,
                "actor_type": ev.actor_type,
                "actor": ev.actor,
                "payload": ev.payload,
                "created_at": ev.created_at,
            }
            for ev in events
        ],
        "returns": ReturnRequestDetailSerializer(list(o.returns.all()), many=True).data,
    }


def _pick_variant(product: Product, size: str) -> Variant:
    qs = product.variants.all()
    if size:
        v = qs.filter(size__iexact=size).first()
        if v:
            return v
    v = qs.first()
    if not v:
        raise ValidationError({"items": f"{product.title} has no sellable variants."})
    return v


@api_view(["GET", "POST"])
@permission_classes([CanManageOrders])
@transaction.atomic
def admin_orders_view(request):
    """GET / POST /api/v1/admin/orders"""
    if request.method == "POST":
        data = request.data
        email = str(data.get("email") or "").strip().lower()
        addr = data.get("shipping_address") or {}
        customer_name = str(addr.get("name") or data.get("customer_name") or "").strip()
        phone = str(addr.get("phone") or data.get("phone") or "").strip()

        if not email and not phone:
            raise ValidationError({"email": "Customer email or phone is required."})
        if (
            not customer_name
            or not str(addr.get("line1") or "").strip()
            or not str(addr.get("city") or "").strip()
        ):
            raise ValidationError({"shipping_address": "Complete shipping address is required."})

        user = None
        if email:
            user = User.objects.filter(email__iexact=email).first()
        if not user and phone:
            user = User.objects.filter(phone=phone).first()
        if not user:
            user = User.objects.create_user(
                phone=phone or None,
                email=email or None,
                full_name=customer_name,
                is_active=True,
                email_verified=bool(email),
            )

        raw_items = data.get("items") or []
        if not raw_items:
            raise ValidationError({"items": "Add at least one product."})

        line_variants = []
        calc_items = []
        for entry in raw_items:
            qty = max(1, int(entry.get("qty") or 1))
            if entry.get("variant_id"):
                variant = Variant.objects.select_related("product").get(id=entry["variant_id"])
            else:
                prod_ref = str(entry.get("product_id") or "")
                try:
                    prod = Product.objects.get(pk=uuid.UUID(prod_ref))
                except (ValueError, Product.DoesNotExist):
                    prod = Product.objects.filter(slug=prod_ref).first()
                if not prod:
                    raise ValidationError({"items": f"Product {prod_ref} not found."})
                variant = _pick_variant(prod, str(entry.get("size") or ""))
            line_variants.append((variant, qty))
            calc_items.append({"variant": variant, "qty": qty, "gift_wrap": bool(data.get("gift"))})

        pay_method = str(data.get("payment") or "upi").lower()
        is_cod = pay_method == "cod"
        breakdown = PriceCalculator.calculate(
            items=calc_items,
            shipping_state=str(addr.get("state") or "Tamil Nadu"),
            is_cod=is_cod,
        )
        pricing = breakdown.to_dict()
        gift_text = str(data.get("gift") or "").strip()

        order = Order.objects.create(
            order_no=_generate_order_number(),
            user=user,
            guest_email=email or (user.email or ""),
            guest_phone=phone or (user.phone or ""),
            status=OrderStatus.CONFIRMED,
            payment_status=PaymentStatus.COD_PENDING if is_cod else PaymentStatus.CAPTURED,
            fulfilment_status=FulfilmentStatus.UNFULFILLED,
            subtotal=pricing["subtotal_paise"],
            discount=pricing["discount_paise"],
            shipping=pricing["shipping_fee_paise"],
            cod_fee=pricing["cod_fee_paise"],
            tax=pricing["tax_paise"],
            total=pricing["total_paise"],
            currency="INR",
            shipping_address=addr,
            billing_address=addr,
            gift_wrap=bool(gift_text),
            notes=gift_text,
            placed_at=timezone.now(),
        )

        for variant, qty in line_variants:
            if variant.product.stock_model != "made_to_order":
                reserve_stock(variant_id=str(variant.id), qty=qty, order=order, actor=request.user)
                commit_sale(variant_id=str(variant.id), qty=qty, order=order, actor=request.user)
            OrderItem.objects.create(
                order=order,
                variant=variant,
                title_snapshot=variant.product.title,
                sku=variant.sku,
                qty=qty,
                unit_price=variant.price_paise,
                tax=0,
                discount=0,
                gift_wrap=bool(gift_text),
                gift_message=gift_text,
            )

        OrderEvent.objects.create(
            order=order,
            type="order_created_manual",
            from_status="",
            to_status=OrderStatus.CONFIRMED,
            actor_type="staff",
            actor=request.user.display_name,
            payload={"payment_method": pay_method, "note": "Manual order"},
        )
        generate_invoice_for_order(order)
        return Response(
            _serialize_admin_order(_find_order(str(order.id))), status=status.HTTP_201_CREATED
        )

    qs = (
        Order.objects.exclude(status__in=EXCLUDED_LIST_STATUSES)
        .select_related("user")
        .prefetch_related(
            Prefetch("items__variant__product__media"),
            "events",
            "shipments",
            "returns__item",
        )
        .order_by("-created_at")
    )
    if st := request.query_params.get("status"):
        qs = qs.filter(status=st)
    if raw_from := parse_date(request.query_params.get("from") or ""):
        qs = qs.filter(created_at__date__gte=raw_from)
    if raw_to := parse_date(request.query_params.get("to") or ""):
        qs = qs.filter(created_at__date__lte=raw_to)

    orders = list(qs[:500])
    redemptions = CouponRedemption.objects.filter(
        order_id__in=[o.id for o in orders]
    ).select_related("coupon")
    coupon_map = {r.order_id: r.coupon.code for r in redemptions}
    return Response([_serialize_admin_order(o, coupon_map=coupon_map) for o in orders])


@api_view(["GET"])
@permission_classes([CanManageOrders])
def admin_order_detail_view(request, order_ref: str):
    """GET /api/v1/admin/orders/{ref}"""
    return Response(_serialize_admin_order(_find_order(order_ref)))


@api_view(["POST"])
@permission_classes([CanFulfilOrders])
def admin_order_pack_view(request, order_ref: str):
    """POST /api/v1/admin/orders/{ref}/pack"""
    o = _find_order(order_ref)
    transition_order_status(
        order=o,
        to_status=OrderStatus.PACKED,
        actor_type="staff",
        actor=request.user.display_name,
        payload={"pack_check": True},
    )
    return Response(_serialize_admin_order(_find_order(str(o.id))))


@api_view(["POST"])
@permission_classes([CanFulfilOrders])
@transaction.atomic
def admin_order_ship_view(request, order_ref: str):
    """POST /api/v1/admin/orders/{ref}/ship  { courier?, tracking? }"""
    o = _find_order(order_ref)
    courier = str(request.data.get("courier") or "").strip()
    tracking = str(request.data.get("tracking") or "").strip()

    shipment = o.shipments.first()
    if not shipment:
        if tracking:
            if Shipment.objects.filter(awb=tracking).exists():
                raise ValidationError({"tracking": "Tracking number already exists."})
            shipment = Shipment.objects.create(
                order=o,
                courier=courier or "Delhivery",
                awb=tracking,
                status=ShipmentStatus.IN_TRANSIT,
                pickup_at=timezone.now(),
            )
            ShipmentEvent.objects.create(
                shipment=shipment,
                status=ShipmentStatus.IN_TRANSIT,
                location="Chennai Warehouse",
                description=f"Shipped with {shipment.courier} ({shipment.awb}).",
            )
        else:
            shipment = create_order_shipment(o, actor=request.user)
            if courier:
                shipment.courier = courier
            shipment.status = ShipmentStatus.IN_TRANSIT
            shipment.pickup_at = timezone.now()
            shipment.save(update_fields=["courier", "status", "pickup_at", "updated_at"])
    elif courier or tracking:
        if courier:
            shipment.courier = courier
        if tracking:
            shipment.awb = tracking
        shipment.status = ShipmentStatus.IN_TRANSIT
        shipment.save(update_fields=["courier", "awb", "status", "updated_at"])

    transition_order_status(
        order=o,
        to_status=OrderStatus.SHIPPED,
        actor_type="staff",
        actor=request.user.display_name,
        payload={"courier": shipment.courier, "tracking": shipment.awb},
    )
    return Response(_serialize_admin_order(_find_order(str(o.id))))


@api_view(["POST"])
@permission_classes([CanFulfilOrders])
def admin_order_out_for_delivery_view(request, order_ref: str):
    """POST /api/v1/admin/orders/{ref}/out-for-delivery"""
    o = _find_order(order_ref)
    o.shipments.update(status=ShipmentStatus.OUT_FOR_DELIVERY)
    transition_order_status(
        order=o,
        to_status=OrderStatus.OUT_FOR_DELIVERY,
        actor_type="staff",
        actor=request.user.display_name,
    )
    return Response(_serialize_admin_order(_find_order(str(o.id))))


@api_view(["POST"])
@permission_classes([CanFulfilOrders])
@transaction.atomic
def admin_order_deliver_view(request, order_ref: str):
    """POST /api/v1/admin/orders/{ref}/deliver"""
    o = _find_order(order_ref)
    now = timezone.now()
    if o.payment_status == PaymentStatus.COD_PENDING:
        o.payment_status = PaymentStatus.COD_COLLECTED
        o.save(update_fields=["payment_status", "updated_at"])
    o.shipments.update(status=ShipmentStatus.DELIVERED, delivered_at=now)
    transition_order_status(
        order=o,
        to_status=OrderStatus.DELIVERED,
        actor_type="staff",
        actor=request.user.display_name,
    )
    return Response(_serialize_admin_order(_find_order(str(o.id))))


@api_view(["POST"])
@permission_classes([CanManageOrders])
def admin_order_cancel_view(request, order_ref: str):
    """POST /api/v1/admin/orders/{ref}/cancel"""
    o = _find_order(order_ref)
    if o.status == OrderStatus.PACKED and staff_role(request.user) not in ("owner", "manager"):
        raise PermissionDenied("Only the Owner or Manager can cancel a packed order.")
    reason = str(request.data.get("reason") or "Cancelled by staff").strip()
    transition_order_status(
        order=o,
        to_status=OrderStatus.CANCELLED,
        actor_type="staff",
        actor=request.user.display_name,
        payload={"reason": reason},
    )
    return Response(_serialize_admin_order(_find_order(str(o.id))))


@api_view(["POST"])
@permission_classes([CanManageOrders])
@transaction.atomic
def admin_order_refund_view(request, order_ref: str):
    """POST /api/v1/admin/orders/{ref}/refund"""
    o = _find_order(order_ref)
    if o.total > 25_000_00 and staff_role(request.user) != "owner":
        raise PermissionDenied("Refunds above ₹25,000 require the Owner role.")
    if o.payments.filter(status=PaymentRecordStatus.CAPTURED).exists():
        initiate_order_refund(order=o, amount=o.total, reason="Cancelled order refund")
    else:
        o.payment_status = PaymentStatus.REFUNDED
        o.save(update_fields=["payment_status", "updated_at"])
    OrderEvent.objects.create(
        order=o,
        type="refund_recorded",
        from_status=o.status,
        to_status=o.status,
        actor_type="staff",
        actor=request.user.display_name,
        payload={"amount_paise": o.total},
    )
    return Response(_serialize_admin_order(_find_order(str(o.id))))


@api_view(["PATCH"])
@permission_classes([CanManageOrders])
def admin_order_address_view(request, order_ref: str):
    """PATCH /api/v1/admin/orders/{ref}/address"""
    o = _find_order(order_ref)
    if o.status not in (OrderStatus.PENDING_PAYMENT, OrderStatus.CONFIRMED):
        raise ValidationError({"status": "Shipping address cannot be edited after packing."})
    addr = request.data.get("shipping_address") or request.data
    if not isinstance(addr, dict) or not str(addr.get("line1") or "").strip():
        raise ValidationError({"shipping_address": "Provide a valid shipping address."})
    o.shipping_address = addr
    if addr.get("phone"):
        o.guest_phone = str(addr["phone"])[:20]
    o.save(update_fields=["shipping_address", "guest_phone", "updated_at"])
    OrderEvent.objects.create(
        order=o,
        type="address_edited",
        from_status=o.status,
        to_status=o.status,
        actor_type="staff",
        actor=request.user.display_name,
    )
    return Response(_serialize_admin_order(_find_order(str(o.id))))


@api_view(["POST"])
@permission_classes([CanManageOrders])
def admin_order_note_view(request, order_ref: str):
    """POST /api/v1/admin/orders/{ref}/notes"""
    o = _find_order(order_ref)
    text = str(request.data.get("text") or "").strip()
    if not text:
        raise ValidationError({"text": "Enter a note."})
    OrderEvent.objects.create(
        order=o,
        type="staff_note",
        from_status=o.status,
        to_status=o.status,
        actor_type="staff",
        actor=request.user.display_name,
        payload={"text": text[:2000]},
    )
    return Response(_serialize_admin_order(_find_order(str(o.id))), status=status.HTTP_201_CREATED)


@api_view(["GET"])
@permission_classes([CanManageOrders])
def admin_shipments_view(request):
    """GET /api/v1/admin/shipments"""
    qs = (
        Shipment.objects.select_related("order__user")
        .prefetch_related("order__events")
        .order_by("-created_at")
    )
    if courier := request.query_params.get("courier"):
        qs = qs.filter(courier=courier)
    out = []
    for s in qs[:500]:
        o = s.order
        addr = o.shipping_address or {}
        shipped_ev = next((e for e in o.events.all() if e.to_status == OrderStatus.SHIPPED), None)
        out.append(
            {
                "id": str(s.id),
                "order_id": str(o.id),
                "order_no": o.order_no,
                "order_status": o.status,
                "customer_name": addr.get("name") or (o.user.display_name if o.user else ""),
                "city": addr.get("city", ""),
                "country": addr.get("country", "India"),
                "courier": s.courier,
                "awb": s.awb,
                "status": s.status,
                "shipped_at": (shipped_ev.created_at if shipped_ev else s.created_at),
                "delivered_at": s.delivered_at,
            }
        )
    return Response(out)
