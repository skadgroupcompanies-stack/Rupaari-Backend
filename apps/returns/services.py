"""Returns, Exchanges, Inspections, and Store Credit business logic."""

import logging
from datetime import timedelta
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.utils import timezone

from apps.core.models import SiteSettings
from apps.inventory.services import restock_return
from apps.orders.models import Order, OrderItem, OrderStatus
from apps.orders.services import transition_order_status
from apps.payments.services import initiate_order_refund
from apps.returns.models import (
    InspectionResult,
    ReturnRequest,
    ReturnResolution,
    ReturnStatus,
    ReturnType,
    StoreCredit,
)

logger = logging.getLogger(__name__)


@transaction.atomic
def create_return_request(
    *,
    order_id: str,
    item_id: str,
    return_type: str = ReturnType.RETURN,
    desired_size: str = "",
    reason_code: str,
    notes: str = "",
    photos: Optional[List[str]] = None,
    user=None,
) -> ReturnRequest:
    """Validates policy eligibility and initiates a return or exchange request."""
    order = Order.objects.select_related("user").get(id=order_id)
    if user and order.user != user:
        raise PermissionError("You can only request returns for your own orders.")

    # 1. Order status check: only DELIVERED orders can be returned
    if order.status != OrderStatus.DELIVERED:
        raise ValueError("Returns can only be requested for delivered orders.")

    # 2. Return window check (measured from actual delivery timestamp, not placement date)
    site_settings = SiteSettings.get_settings()
    window_days = site_settings.return_window_days
    delivered_event = (
        order.events.filter(to_status=OrderStatus.DELIVERED).order_by("-created_at").first()
    )
    delivery_date = (
        delivered_event.created_at if delivered_event else (order.placed_at or order.created_at)
    )
    if timezone.now() > (delivery_date + timedelta(days=window_days)):
        raise ValueError(f"The return window of {window_days} days has expired for this order.")

    # 3. Item check & made-to-order exclusion
    item = OrderItem.objects.select_related("variant__product").get(id=item_id, order=order)
    if item.variant.product.stock_model == "made_to_order":
        raise ValueError(
            "Customised and made-to-order items are not eligible for standard returns."
        )

    # 4. If size exchange, check replacement variant
    exchange_var = None
    if return_type == ReturnType.EXCHANGE and desired_size:
        exchange_var = item.variant.product.variants.filter(size=desired_size).first()

    return_obj = ReturnRequest.objects.create(
        order=order,
        item=item,
        type=return_type,
        desired_size=desired_size,
        exchange_variant=exchange_var,
        reason_code=reason_code,
        notes=notes,
        photos=photos or [],
        status=ReturnStatus.REQUESTED,
    )

    # Transition order state
    transition_order_status(
        order=order,
        to_status=OrderStatus.RETURN_REQUESTED,
        actor_type="customer",
        actor=(user.phone or user.email or str(user.id)) if user else order.guest_phone,
        payload={
            "return_id": str(return_obj.id),
            "type": return_type,
            "desired_size": desired_size,
        },
    )

    return return_obj


@transaction.atomic
def approve_return(return_obj: ReturnRequest, actor=None) -> ReturnRequest:
    """Staff approves return request and authorizes reverse pickup."""
    return_obj.status = ReturnStatus.APPROVED
    return_obj.save(update_fields=["status", "updated_at"])

    transition_order_status(
        order=return_obj.order,
        to_status=OrderStatus.RETURN_APPROVED,
        actor_type="staff",
        actor=getattr(actor, "phone", None) or getattr(actor, "email", None) or "staff",
        payload={"return_id": str(return_obj.id)},
    )
    return return_obj


@transaction.atomic
def inspect_and_restock_return(
    *,
    return_obj: ReturnRequest,
    result: str,
    notes: str = "",
    photos: Optional[List[str]] = None,
    actor=None,
) -> ReturnRequest:
    """Records vault inspection result. If ACCEPTED, restocks piece to warehouse."""
    return_obj.inspection_result = result
    return_obj.inspection_notes = notes
    return_obj.inspection_photos = photos or []
    return_obj.inspected_by = actor
    return_obj.inspected_at = timezone.now()
    return_obj.status = ReturnStatus.INSPECTED
    return_obj.save()

    if result == InspectionResult.ACCEPTED:
        # Restock back to available inventory
        restock_return(
            variant_id=str(return_obj.item.variant_id),
            qty=return_obj.item.qty,
            return_request=return_obj,
            actor=actor,
            note=f"Pristine return accepted for {return_obj.order.order_no}",
        )
    elif result in (InspectionResult.DAMAGED, InspectionResult.ALTERED):
        logger.warning(
            "Return %s failed inspection with result %s. Quarantined without restock.",
            return_obj.id,
            result,
        )

    return return_obj


@transaction.atomic
def resolve_return(
    *,
    return_obj: ReturnRequest,
    resolution: str,
    actor=None,
) -> Dict[str, Any]:
    """Executes final resolution: refund to source, store credit with bonus, or exchange."""
    order = return_obj.order
    item = return_obj.item
    refund_amount = item.unit_price * item.qty

    return_obj.resolution = resolution
    return_obj.resolved_at = timezone.now()
    return_obj.status = ReturnStatus.RESOLVED
    return_obj.save()

    outcome: Dict[str, Any] = {"resolution": resolution}

    if resolution == ReturnResolution.REFUND_ORIGINAL:
        refund = initiate_order_refund(
            order=order,
            amount=refund_amount,
            return_request=return_obj,
            reason=f"Return refund for {item.sku}",
        )
        outcome["refund_id"] = str(refund.id)
        outcome["amount_paise"] = refund.amount

    elif resolution == ReturnResolution.STORE_CREDIT:
        if not order.user:
            raise ValueError("Store credit can only be issued to a registered customer account.")
        # Add 5% bonus to store credit to encourage retention
        bonus_pct = 5
        bonus_amount = (refund_amount * bonus_pct) // 100
        total_credit = refund_amount + bonus_amount

        credit = StoreCredit.objects.create(
            user=order.user,
            amount=total_credit,
            balance=total_credit,
            bonus_percentage=bonus_pct,
            source=f"Return {return_obj.id}",
            expires_at=timezone.now() + timedelta(days=365),
        )
        outcome["store_credit_id"] = str(credit.id)
        outcome["credit_amount_paise"] = total_credit

    elif resolution == ReturnResolution.EXCHANGE_ORDER:
        outcome["note"] = "Exchange order linked. Dispatched after price difference settlement."

    return outcome
