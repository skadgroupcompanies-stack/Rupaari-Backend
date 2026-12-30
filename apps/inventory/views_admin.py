"""Back-office Inventory & Stock Ledger APIs."""

import uuid

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.accounts.roles import CATALOGUE_ROLES, roles_permission
from apps.catalog.models import Product, Variant
from apps.inventory.models import Inventory, StockMovement
from apps.inventory.services import adjust_inventory, receive_stock

CanManageInventory = roles_permission(*CATALOGUE_ROLES, "operations")


def _find_product(ref: str) -> Product:
    try:
        obj = Product.objects.filter(pk=uuid.UUID(str(ref))).first()
    except ValueError:
        obj = Product.objects.filter(slug=ref).first()
    if not obj:
        raise NotFound("Product not found.")
    return obj


@api_view(["GET"])
@permission_classes([CanManageInventory])
def admin_inventory_ledger_view(request):
    """GET /api/v1/admin/inventory/ledger"""
    qs = StockMovement.objects.select_related("variant__product", "actor").order_by("-created_at")
    if move_type := request.query_params.get("type"):
        qs = qs.filter(type=move_type)
    if q := request.query_params.get("q", "").strip():
        qs = (
            qs.filter(variant__product__title__icontains=q)
            | qs.filter(variant__sku__icontains=q)
            | qs.filter(note__icontains=q)
        )
    limit = min(500, int(request.query_params.get("limit") or 200))
    rows = []
    for m in qs[:limit]:
        rows.append(
            {
                "id": str(m.id),
                "at": m.created_at,
                "product_id": str(m.variant.product_id),
                "product_title": m.variant.product.title,
                "product_slug": m.variant.product.slug,
                "sku": m.variant.sku,
                "size": m.variant.size or None,
                "color_name": m.variant.color_name,
                "type": m.type,
                "qty": m.qty,
                "by": m.actor.display_name if m.actor else "System",
                "note": m.note,
            }
        )
    return Response(rows)


@api_view(["POST"])
@permission_classes([CanManageInventory])
def admin_inventory_move_view(request):
    """POST /api/v1/admin/inventory/move  (mode: receive | adjust)"""
    mode = str(request.data.get("mode") or "").strip().lower()
    if mode not in ("receive", "adjust"):
        raise ValidationError({"mode": "Mode must be receive or adjust."})

    product_ref = str(request.data.get("product_id") or "").strip()
    variant_id = str(request.data.get("variant_id") or "").strip()
    size = str(request.data.get("size") or "").strip()
    note = str(request.data.get("note") or "").strip()

    try:
        qty = int(request.data.get("qty"))
    except (TypeError, ValueError) as err:
        raise ValidationError({"qty": "Quantity must be a whole number."}) from err

    if mode == "receive" and qty < 1:
        raise ValidationError({"qty": "Enter how many pieces arrived."})
    if mode == "adjust" and (qty < 0 or not note):
        raise ValidationError({"qty": "Count >= 0 and a reason are required for adjustments."})

    if variant_id:
        variants = list(Variant.objects.filter(pk=variant_id))
    elif product_ref:
        product = _find_product(product_ref)
        qs = product.variants.all()
        if size:
            qs = qs.filter(size__iexact=size)
        variants = list(qs)
    else:
        raise ValidationError({"product_id": "Product or variant is required."})

    if not variants:
        raise NotFound("No matching stock variant found.")

    updated = []
    for v in variants:
        Inventory.objects.get_or_create(variant=v, defaults={"on_hand": 0})
        try:
            if mode == "receive":
                inv = receive_stock(variant_id=str(v.id), qty=qty, reason=note, actor=request.user)
            else:
                inv = adjust_inventory(
                    variant_id=str(v.id), new_on_hand=qty, reason=note, actor=request.user
                )
        except ValueError as err:
            raise ValidationError({"qty": str(err)}) from err
        updated.append(
            {
                "variant_id": str(v.id),
                "sku": v.sku,
                "size": v.size,
                "on_hand": inv.on_hand,
                "reserved": inv.reserved,
            }
        )

    return Response({"status": "ok", "updated": updated}, status=status.HTTP_200_OK)
