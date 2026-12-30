"""Public coupon validation and active promotional offers."""

from django.db.models import F
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.core.exceptions import CouponValidationError
from apps.pricing.models import Coupon, CouponType
from apps.pricing.services import PriceCalculator


def serialize_public_coupon(c: Coupon) -> dict:
    return {
        "id": str(c.id),
        "code": c.code,
        "type": c.type,
        "value": c.value if c.type == CouponType.PERCENT else c.value / 100,
        "min_bag": c.min_cart_paise / 100,
        "max_discount": c.max_discount_paise / 100 if c.max_discount_paise else None,
        "starts_at": c.starts_at.date().isoformat(),
        "ends_at": c.ends_at.date().isoformat(),
    }


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def public_offers_active_view(request):
    """GET /api/v1/offers/active"""
    now = timezone.now()
    qs = Coupon.objects.filter(
        is_active=True,
        starts_at__lte=now,
        ends_at__gte=now,
        usage_count__lt=F("usage_limit"),
    ).order_by("-created_at")
    return Response([serialize_public_coupon(c) for c in qs])


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def coupon_validate_view(request):
    """POST /api/v1/coupons/validate  { code, subtotal_rupees? | subtotal_paise? }"""
    code = str(request.data.get("code") or "").strip()
    if "subtotal_paise" in request.data:
        subtotal_paise = max(0, int(request.data.get("subtotal_paise") or 0))
    else:
        subtotal_paise = max(0, round(float(request.data.get("subtotal_rupees") or 0) * 100))

    user = request.user if request.user.is_authenticated else None
    try:
        coupon = PriceCalculator.validate_coupon(code, subtotal_paise, user)
    except CouponValidationError as err:
        return Response(
            {
                "ok": False,
                "message": str(err.detail),
                "discount_paise": 0,
                "discount_rupees": 0,
                "free_shipping": False,
            },
            status=status.HTTP_200_OK,
        )

    discount_paise = 0
    free_shipping = False
    if coupon.type == CouponType.PERCENT:
        raw = (subtotal_paise * coupon.value) // 100
        discount_paise = min(raw, coupon.max_discount_paise) if coupon.max_discount_paise else raw
    elif coupon.type == CouponType.FLAT:
        discount_paise = min(subtotal_paise, coupon.value)
    elif coupon.type == CouponType.FREE_SHIPPING:
        free_shipping = True

    msg = (
        "Free delivery applied."
        if free_shipping
        else f"{coupon.code} applied. You save ₹{discount_paise // 100:,}."
    )
    return Response(
        {
            "ok": True,
            "message": msg,
            "coupon": serialize_public_coupon(coupon),
            "discount_paise": discount_paise,
            "discount_rupees": discount_paise / 100,
            "free_shipping": free_shipping,
        }
    )
