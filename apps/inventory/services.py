"""Inventory and Stock Ledger business logic.
Implements Non-Negotiable Rule 1: High-concurrency one-of-one stock protection.
"""

import logging

from django.db import transaction
from django.db.models import F

from apps.core.exceptions import StockConflictError
from apps.inventory.models import Inventory, MovementType, StockMovement

logger = logging.getLogger(__name__)


@transaction.atomic
def reserve_stock(*, variant_id: str, qty: int, order, actor=None) -> None:
    """Reserves stock for an in-progress checkout under row-level lock.

    Raises StockConflictError (HTTP 409) if on_hand - reserved < qty.
    """
    if qty <= 0:
        raise ValueError("Reserved quantity must be strictly greater than zero.")

    # Select row with lock
    try:
        inv = Inventory.objects.select_for_update().get(variant_id=variant_id)
    except Inventory.DoesNotExist:
        raise StockConflictError("Inventory record does not exist for this variant.") from None

    if (inv.on_hand - inv.reserved) < qty:
        logger.warning(
            "Stock conflict for variant %s. On hand: %d, Reserved: %d, Requested: %d",
            variant_id,
            inv.on_hand,
            inv.reserved,
            qty,
        )
        raise StockConflictError(
            detail="The requested saree is no longer available in the requested quantity.",
            data={"variant_id": str(variant_id), "available": max(0, inv.on_hand - inv.reserved)},
        )

    # Increment reserved
    Inventory.objects.filter(pk=inv.pk).update(reserved=F("reserved") + qty)

    # Append to movement ledger
    StockMovement.objects.create(
        variant_id=variant_id,
        type=MovementType.RESERVE,
        qty=qty,
        ref_type="order",
        ref_id=str(order.id),
        actor=actor,
        note=f"Checkout lock for order {getattr(order, 'order_no', order.id)}",
    )


@transaction.atomic
def release_reservation(
    *, variant_id: str, qty: int, order, actor=None, reason: str = "Checkout expired or cancelled"
) -> None:
    """Releases reserved stock back into available inventory."""
    if qty <= 0:
        return

    try:
        inv = Inventory.objects.select_for_update().get(variant_id=variant_id)
    except Inventory.DoesNotExist:
        return

    # Decrement reserved safely
    released_qty = min(inv.reserved, qty)
    if released_qty > 0:
        Inventory.objects.filter(pk=inv.pk).update(reserved=F("reserved") - released_qty)
        StockMovement.objects.create(
            variant_id=variant_id,
            type=MovementType.RELEASE,
            qty=-released_qty,
            ref_type="order",
            ref_id=str(order.id),
            actor=actor,
            note=reason,
        )


@transaction.atomic
def commit_sale(*, variant_id: str, qty: int, order, actor=None) -> None:
    """Permanently commits the sale: decrements on_hand and reserved simultaneously."""
    if qty <= 0:
        return

    inv = Inventory.objects.select_for_update().get(variant_id=variant_id)
    if inv.on_hand < qty:
        raise StockConflictError(
            detail="Insufficient on-hand stock to commit sale.",
            data={"variant_id": str(variant_id), "on_hand": inv.on_hand, "requested": qty},
        )
    decrement_reserved = min(inv.reserved, qty)

    Inventory.objects.filter(pk=inv.pk).update(
        on_hand=F("on_hand") - qty,
        reserved=F("reserved") - decrement_reserved,
    )

    StockMovement.objects.create(
        variant_id=variant_id,
        type=MovementType.SALE,
        qty=-qty,
        ref_type="order",
        ref_id=str(order.id),
        actor=actor,
        note=f"Payment captured for order {getattr(order, 'order_no', order.id)}",
    )


@transaction.atomic
def restock_cancelled_order(
    *, variant_id: str, qty: int, order, actor=None, note: str = ""
) -> None:
    """Restores on_hand stock when a previously CONFIRMED or PACKED order is cancelled."""
    if qty <= 0:
        return

    inv = Inventory.objects.select_for_update().get(variant_id=variant_id)
    Inventory.objects.filter(pk=inv.pk).update(on_hand=F("on_hand") + qty)

    StockMovement.objects.create(
        variant_id=variant_id,
        type=MovementType.RETURN,
        qty=qty,
        ref_type="order_cancellation",
        ref_id=str(order.id),
        actor=actor,
        note=note
        or f"Restocked after cancellation of order {getattr(order, 'order_no', order.id)}",
    )


@transaction.atomic
def restock_return(
    *, variant_id: str, qty: int, return_request, actor=None, note: str = ""
) -> None:
    """Restocks inspected, pristine saree returns into warehouse inventory."""
    if qty <= 0:
        return

    inv = Inventory.objects.select_for_update().get(variant_id=variant_id)
    Inventory.objects.filter(pk=inv.pk).update(on_hand=F("on_hand") + qty)

    StockMovement.objects.create(
        variant_id=variant_id,
        type=MovementType.RETURN,
        qty=qty,
        ref_type="return_request",
        ref_id=str(return_request.id),
        actor=actor,
        note=note or "Restocked after return inspection passed",
    )


@transaction.atomic
def receive_stock(*, variant_id: str, qty: int, reason: str, actor) -> Inventory:
    """Records incoming inventory pieces and writes a RECEIVE movement."""
    if qty <= 0:
        raise ValueError("Quantity received must be at least 1.")

    inv = Inventory.objects.select_for_update().get(variant_id=variant_id)
    inv.on_hand = F("on_hand") + qty
    inv.save(update_fields=["on_hand", "updated_at"])
    inv.refresh_from_db()

    StockMovement.objects.create(
        variant_id=variant_id,
        type=MovementType.RECEIVE,
        qty=qty,
        ref_type="manual_receive",
        ref_id=str(inv.id),
        actor=actor,
        note=(reason or "").strip() or "Stock received",
    )
    return inv


@transaction.atomic
def adjust_inventory(*, variant_id: str, new_on_hand: int, reason: str, actor) -> Inventory:
    """Manually adjusts inventory count with mandatory audit reason."""
    if not reason or not reason.strip():
        raise ValueError("A reason is required for manual stock adjustments.")

    inv = Inventory.objects.select_for_update().get(variant_id=variant_id)
    diff = new_on_hand - inv.on_hand

    if new_on_hand < inv.reserved:
        raise ValueError(
            f"Cannot set on_hand ({new_on_hand}) below currently reserved ({inv.reserved})."
        )

    inv.on_hand = new_on_hand
    inv.save(update_fields=["on_hand", "updated_at"])

    StockMovement.objects.create(
        variant_id=variant_id,
        type=MovementType.ADJUST,
        qty=diff,
        ref_type="manual_adjustment",
        ref_id=str(inv.id),
        actor=actor,
        note=reason,
    )
    return inv


@transaction.atomic
def mark_as_sold_offline(*, variant_id: str, qty: int, actor, note: str) -> None:
    """Marks one-of-one piece sold directly in-store or over WhatsApp to prevent web desync."""
    inv = Inventory.objects.select_for_update().get(variant_id=variant_id)
    if (inv.on_hand - inv.reserved) < qty:
        raise StockConflictError("Insufficient stock to record offline sale.")

    Inventory.objects.filter(pk=inv.pk).update(on_hand=F("on_hand") - qty)

    StockMovement.objects.create(
        variant_id=variant_id,
        type=MovementType.OFFLINE_SALE,
        qty=-qty,
        ref_type="offline_sale",
        ref_id=str(variant_id),
        actor=actor,
        note=note or "Sold offline in showroom / WhatsApp order",
    )
