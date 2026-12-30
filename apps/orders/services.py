"""Authoritative Order State Machine, Checkout, and Lifecycle Service.
Implements Non-Negotiable Rule 1, 4, 7, 8, and the exact Checkout Critical Path.
"""

import logging
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.cart.models import Bag, BagStatus
from apps.cart.services import revalidate_bag
from apps.core.exceptions import OrderStateTransitionError, StockConflictError
from apps.core.models import SiteSettings
from apps.inventory.services import (
    commit_sale,
    release_reservation,
    reserve_stock,
    restock_cancelled_order,
)
from apps.orders.models import (
    FulfilmentStatus,
    Invoice,
    Order,
    OrderEvent,
    OrderItem,
    OrderStatus,
    PaymentStatus,
)
from apps.pricing.services import PriceCalculator

logger = logging.getLogger(__name__)

# Strict Single State Transition Table (Section 7.1)
ORDER_TRANSITIONS: Dict[str, List[str]] = {
    OrderStatus.DRAFT: [OrderStatus.PENDING_PAYMENT, OrderStatus.EXPIRED, OrderStatus.CANCELLED],
    OrderStatus.PENDING_PAYMENT: [
        OrderStatus.CONFIRMED,
        OrderStatus.PAYMENT_FAILED,
        OrderStatus.EXPIRED,
        OrderStatus.CANCELLED,
    ],
    OrderStatus.CONFIRMED: [OrderStatus.PACKED, OrderStatus.CANCELLED],
    OrderStatus.PACKED: [OrderStatus.SHIPPED, OrderStatus.CANCELLED],
    OrderStatus.SHIPPED: [
        OrderStatus.OUT_FOR_DELIVERY,
        OrderStatus.DELIVERY_FAILED,
        OrderStatus.RTO,
    ],
    OrderStatus.OUT_FOR_DELIVERY: [OrderStatus.DELIVERED, OrderStatus.DELIVERY_FAILED],
    OrderStatus.DELIVERY_FAILED: [OrderStatus.OUT_FOR_DELIVERY, OrderStatus.RTO],
    OrderStatus.DELIVERED: [OrderStatus.CLOSED, OrderStatus.RETURN_REQUESTED],
    OrderStatus.RETURN_REQUESTED: [OrderStatus.RETURN_APPROVED, OrderStatus.RETURN_REJECTED],
    OrderStatus.RETURN_APPROVED: [OrderStatus.CLOSED],
    OrderStatus.RETURN_REJECTED: [OrderStatus.CLOSED],
    OrderStatus.CANCELLED: [],
    OrderStatus.EXPIRED: [],
    OrderStatus.PAYMENT_FAILED: [],
    OrderStatus.CLOSED: [],
}


def _generate_order_number() -> str:
    """Generates unique sequential order reference like RUP-2027-000123."""
    now = timezone.now()
    year = now.year if now.month >= 4 else now.year
    prefix = f"RUP-{year}-"
    last_order = Order.objects.filter(order_no__startswith=prefix).order_by("-order_no").first()
    if last_order and last_order.order_no.startswith(prefix):
        try:
            seq = int(last_order.order_no.split("-")[-1]) + 1
        except Exception:
            seq = 1
    else:
        seq = 1
    return f"{prefix}{seq:06d}"


@transaction.atomic
def start_checkout(
    *,
    bag: Bag,
    shipping_address: Dict[str, Any],
    billing_address: Optional[Dict[str, Any]] = None,
    utm_data: Optional[Dict[str, str]] = None,
    actor=None,
) -> Order:
    """Checkout Critical Path Step 1 & 2:
    1. Validates bag (live, price unchanged, stock available) -> 409 if changed.
    2. Under transaction.atomic(): locks inventory rows via select_for_update(),
       increases reserved, creates Draft order with frozen prices, writes StockMovement,
       and schedules release_reservation with countdown = reservation minutes.
    """
    revalidation = revalidate_bag(bag)
    if revalidation["has_conflicts"]:
        raise StockConflictError(
            detail="Catalogue prices or stock availability changed. Please review your updated bag.",
            data={"bag": revalidation},
        )

    if not revalidation["items"]:
        raise ValueError("Cannot checkout an empty shopping bag.")

    # Recalculate authoritative pricing with destination shipping state for CGST/SGST vs IGST
    shipping_state = shipping_address.get("state")
    bag_items = list(bag.items.select_related("variant__product").all())
    calc_items = [
        {"variant": bi.variant, "qty": bi.qty, "gift_wrap": bi.gift_wrap} for bi in bag_items
    ]
    pricing_breakdown = PriceCalculator.calculate(
        items=calc_items,
        coupon_code=bag.coupon.code if bag.coupon else None,
        user=bag.user,
        shipping_state=shipping_state,
    )
    pricing = pricing_breakdown.to_dict()
    order_no = _generate_order_number()
    site_settings = SiteSettings.get_settings()

    user = bag.user if (bag.user and bag.user.is_authenticated) else None
    guest_phone = (user.phone if user and user.phone else "") or shipping_address.get("phone", "")
    guest_email = ((user.email or "") if user else "") or shipping_address.get("email", "")

    order = Order.objects.create(
        order_no=order_no,
        user=user,
        guest_email=guest_email,
        guest_phone=guest_phone,
        status=OrderStatus.DRAFT,
        payment_status=PaymentStatus.UNPAID,
        fulfilment_status=FulfilmentStatus.UNFULFILLED,
        subtotal=pricing["subtotal_paise"],
        discount=pricing["discount_paise"],
        shipping=pricing["shipping_fee_paise"],
        cod_fee=pricing["cod_fee_paise"],
        tax=pricing["tax_paise"],
        total=pricing["total_paise"],
        currency="INR",
        shipping_address=shipping_address,
        billing_address=billing_address or shipping_address,
        gift_wrap=any(i["gift_wrap"] for i in revalidation["items"]),
        utm_source=(utm_data or {}).get("utm_source", ""),
        utm_medium=(utm_data or {}).get("utm_medium", ""),
        utm_campaign=(utm_data or {}).get("utm_campaign", ""),
    )

    # Lock stock and create line items
    for item in revalidation["items"]:
        # Reserve under atomic row lock (Non-Negotiable Rule 1)
        reserve_stock(
            variant_id=item["variant_id"],
            qty=item["qty"],
            order=order,
            actor=actor,
        )

        OrderItem.objects.create(
            order=order,
            variant_id=item["variant_id"],
            title_snapshot=item["product_title"],
            sku=item["sku"],
            qty=item["qty"],
            unit_price=item["price_paise"],
            tax=0,  # line tax calculated by proportion
            discount=0,
            image_snapshot=item["image"] or "",
            gift_wrap=item["gift_wrap"],
            gift_message=item["gift_message"],
        )

    # Record coupon redemption and increment usage counter atomically
    if bag.coupon and pricing.get("coupon_applied"):
        from apps.pricing.models import Coupon, CouponRedemption

        Coupon.objects.filter(pk=bag.coupon.pk).update(usage_count=F("usage_count") + 1)
        CouponRedemption.objects.create(
            coupon=bag.coupon,
            user=user,
            order_id=order.id,
            discount_paise=pricing["discount_paise"],
        )

    # Mark bag as ordered so checked-out items do not remain stale
    bag.status = BagStatus.ORDERED
    bag.save(update_fields=["status", "updated_at"])

    # Record Draft event
    OrderEvent.objects.create(
        order=order,
        type="order_created",
        from_status="",
        to_status=OrderStatus.DRAFT,
        actor_type="customer" if user else "guest",
        actor=(user.phone or user.email or str(user.id)) if user else guest_phone,
        payload={"pricing": pricing, "reservation_minutes": site_settings.reservation_minutes},
    )

    # Schedule asynchronous reservation release after countdown
    countdown_seconds = site_settings.reservation_minutes * 60
    transaction.on_commit(
        lambda: schedule_reservation_expiry(order_id=str(order.id), countdown=countdown_seconds)
    )

    return order


def schedule_reservation_expiry(order_id: str, countdown: int):
    """Enqueues Celery task to release reservation on expiration."""
    try:
        from apps.orders.tasks import release_reservation_task

        release_reservation_task.apply_async((order_id,), countdown=countdown)
    except Exception as e:
        logger.warning("Could not dispatch release_reservation_task: %s", e)


@transaction.atomic
def transition_order_status(
    *,
    order: Order,
    to_status: str,
    actor_type: str = "system",
    actor: str = "",
    payload: Optional[Dict[str, Any]] = None,
) -> Order:
    """Enforces the strict order state machine.

    Any illegal transition raises OrderStateTransitionError.
    Writes OrderEvent, executes stock mutations, and triggers notifications.
    """
    from_status = order.status
    allowed_next = ORDER_TRANSITIONS.get(from_status, [])

    if to_status not in allowed_next:
        raise OrderStateTransitionError(
            f"Cannot transition order {order.order_no} from '{from_status}' to '{to_status}'."
        )

    order.status = to_status
    now = timezone.now()

    # Terminal cancellation / expiry / failed: release reserved stock or restock committed stock
    if to_status in (OrderStatus.CANCELLED, OrderStatus.EXPIRED, OrderStatus.PAYMENT_FAILED):
        order.cancelled_at = now
        reason = (payload or {}).get("reason", f"Order {to_status}")
        order.cancellation_reason = reason

        if (
            from_status in (OrderStatus.CONFIRMED, OrderStatus.PACKED)
            and to_status == OrderStatus.CANCELLED
        ):
            # Stock was already committed via commit_sale -> restore on_hand
            for item in order.items.all():
                restock_cancelled_order(
                    variant_id=str(item.variant_id),
                    qty=item.qty,
                    order=order,
                    note=reason,
                )
        else:
            for item in order.items.all():
                release_reservation(
                    variant_id=str(item.variant_id),
                    qty=item.qty,
                    order=order,
                    reason=reason,
                )

        # If payment was already captured, start gateway refund
        if order.payment_status == PaymentStatus.CAPTURED:
            from apps.payments.services import initiate_order_refund

            initiate_order_refund(order=order, reason="Order cancelled after payment")

    # Payment Confirmation: commit permanent stock decrement
    elif to_status == OrderStatus.CONFIRMED:
        order.placed_at = now
        for item in order.items.all():
            commit_sale(
                variant_id=str(item.variant_id),
                qty=item.qty,
                order=order,
            )

    # Shipped
    elif to_status == OrderStatus.SHIPPED:
        order.fulfilment_status = FulfilmentStatus.SHIPPED

    # Delivered
    elif to_status == OrderStatus.DELIVERED:
        order.fulfilment_status = FulfilmentStatus.DELIVERED

    order.save()

    # Log immutable event
    OrderEvent.objects.create(
        order=order,
        type="status_changed",
        from_status=from_status,
        to_status=to_status,
        actor_type=actor_type,
        actor=actor,
        payload=payload or {},
    )

    # Trigger post-transition hooks (Invoices, Notifications, GA4/Meta CAPI)
    transaction.on_commit(
        lambda: handle_order_transition_side_effects(order=order, to_status=to_status)
    )

    return order


def handle_order_transition_side_effects(order: Order, to_status: str):
    """Dispatches notifications, GST invoice creation, and analytics on commit."""
    from apps.notifications.models import NotificationChannel, NotificationEvent
    from apps.notifications.services import send_notification

    recipient_phone = order.guest_phone or (
        order.user.phone if order.user and order.user.phone else ""
    )
    recipient_email = order.guest_email or (
        order.user.email if order.user and order.user.email else ""
    )

    if to_status == OrderStatus.CONFIRMED:
        # 1. Generate GST tax invoice PDF
        try:
            generate_invoice_for_order(order)
        except Exception as e:
            logger.error("Failed to generate invoice for %s: %s", order.order_no, e)

        # 2. Dispatch notifications
        if recipient_phone:
            send_notification(
                event=NotificationEvent.ORDER_CONFIRMED,
                recipient=recipient_phone,
                channel=NotificationChannel.WHATSAPP,
                context={"order_no": order.order_no, "total": order.total / 100.0},
                user=order.user,
            )
        if recipient_email:
            send_notification(
                event=NotificationEvent.ORDER_CONFIRMED,
                recipient=recipient_email,
                channel=NotificationChannel.EMAIL,
                context={
                    "order_no": order.order_no,
                    "total": order.total / 100.0,
                    "subject": f"Your RUPAARI Order {order.order_no} is Confirmed",
                },
                user=order.user,
            )

    elif to_status == OrderStatus.SHIPPED:
        shipment = order.shipments.first()
        awb = shipment.awb if shipment else ""
        if recipient_phone:
            send_notification(
                event=NotificationEvent.ORDER_SHIPPED,
                recipient=recipient_phone,
                channel=NotificationChannel.WHATSAPP,
                context={"order_no": order.order_no, "awb": awb},
                user=order.user,
            )

    elif to_status == OrderStatus.DELIVERED:
        if recipient_phone:
            send_notification(
                event=NotificationEvent.DELIVERED,
                recipient=recipient_phone,
                channel=NotificationChannel.WHATSAPP,
                context={"order_no": order.order_no},
                user=order.user,
            )

    elif to_status == OrderStatus.CANCELLED:
        reason = order.cancellation_reason or "Order cancelled"
        if recipient_email:
            send_notification(
                event=NotificationEvent.ORDER_CANCELLED,
                recipient=recipient_email,
                channel=NotificationChannel.EMAIL,
                context={
                    "order_no": order.order_no,
                    "reason": reason,
                    "subject": f"Your RUPAARI Order {order.order_no} has been Cancelled",
                    "body": (
                        f"Your RUPAARI order {order.order_no} has been cancelled.\n"
                        f"Reason: {reason}\n\n"
                        "If you paid online, your refund has been initiated and will reflect in 5–7 business days."
                    ),
                },
                user=order.user,
            )
        if recipient_phone:
            send_notification(
                event=NotificationEvent.ORDER_CANCELLED,
                recipient=recipient_phone,
                channel=NotificationChannel.WHATSAPP,
                context={"order_no": order.order_no, "reason": reason},
                user=order.user,
            )


def generate_invoice_for_order(order: Order) -> Invoice:
    """Creates a sequential GST tax invoice per fiscal year (April–March)."""
    now = timezone.now()
    fiscal_start = now.year if now.month >= 4 else (now.year - 1)
    fiscal_end_str = str(fiscal_start + 1)[2:]
    fy_str = f"{fiscal_start}-{fiscal_end_str}"

    prefix = f"RUP/{fy_str}/"
    last_invoice = Invoice.objects.filter(financial_year=fy_str).order_by("-invoice_number").first()
    if last_invoice and last_invoice.invoice_number.startswith(prefix):
        try:
            seq = int(last_invoice.invoice_number.split("/")[-1]) + 1
        except Exception:
            seq = 1
    else:
        seq = 1

    inv_num = f"{prefix}{seq:04d}"
    invoice, _ = Invoice.objects.get_or_create(
        order=order,
        defaults={"invoice_number": inv_num, "financial_year": fy_str},
    )
    return invoice


@transaction.atomic
def create_manual_admin_order(
    *,
    customer_phone: str,
    customer_name: str,
    items_data: list,
    shipping_address: dict,
    staff_actor,
    billing_address: dict = None,
    payment_method: str = "offline_whatsapp",
    notes: str = "",
) -> Order:
    """Creates a manual order from staff/admin (e.g. for VIP WhatsApp boutique sales).

    Validates stock, calculates pricing, commits inventory, sets status to Confirmed,
    and logs the initiating staff actor.
    """
    from apps.accounts.models import User
    from apps.catalog.models import Variant
    from apps.pricing.services import PriceCalculator

    phone = customer_phone.strip()
    user, _ = User.objects.get_or_create(
        phone=phone,
        defaults={"full_name": customer_name, "is_active": True, "phone_verified": True},
    )

    line_variants = []
    calc_items = []
    for itm in items_data:
        variant = Variant.objects.select_related("product").get(id=itm["variant_id"])
        qty = itm.get("qty", 1)
        line_variants.append((variant, qty))
        calc_items.append(
            {
                "variant": variant,
                "qty": qty,
                "gift_wrap": False,
            }
        )

    breakdown = PriceCalculator.calculate(
        items=calc_items,
        shipping_state=shipping_address.get("state", "Tamil Nadu"),
        is_cod=(payment_method == "cod"),
    )
    pricing = breakdown.to_dict()

    order = Order.objects.create(
        order_no=_generate_order_number(),
        user=user,
        guest_phone=phone,
        guest_email=shipping_address.get("email", ""),
        status=OrderStatus.CONFIRMED,
        payment_status=PaymentStatus.CAPTURED,
        fulfilment_status=FulfilmentStatus.UNFULFILLED,
        subtotal=pricing["subtotal_paise"],
        discount=pricing["discount_paise"],
        shipping=pricing["shipping_fee_paise"],
        cod_fee=pricing["cod_fee_paise"],
        tax=pricing["tax_paise"],
        total=pricing["total_paise"],
        currency="INR",
        shipping_address=shipping_address,
        billing_address=billing_address or shipping_address,
        notes=notes,
    )

    for variant, qty in line_variants:
        reserve_stock(variant_id=str(variant.id), qty=qty, order=order, actor=staff_actor)
        commit_sale(variant_id=str(variant.id), qty=qty, order=order, actor=staff_actor)

        OrderItem.objects.create(
            order=order,
            variant=variant,
            title_snapshot=variant.product.title,
            sku=variant.sku,
            qty=qty,
            unit_price=variant.price_paise,
            tax=0,
            discount=0,
        )

    OrderEvent.objects.create(
        order=order,
        type="order_created_manual",
        from_status="",
        to_status=OrderStatus.CONFIRMED,
        actor_type="staff",
        actor=getattr(staff_actor, "email", str(staff_actor)),
        payload={"notes": notes, "payment_method": payment_method},
    )

    generate_invoice_for_order(order=order)
    return order
