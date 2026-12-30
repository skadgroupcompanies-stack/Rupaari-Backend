"""Back-office Coupons / Offers CRUD API."""

from datetime import datetime, time
from zoneinfo import ZoneInfo

from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.accounts.roles import OFFER_ROLES, roles_permission
from apps.pricing.models import Coupon, CouponType

IST = ZoneInfo("Asia/Kolkata")
CanManageOffers = roles_permission(*OFFER_ROLES)
CanDeleteOffers = roles_permission("owner")


def _serialize_admin_coupon(c: Coupon) -> dict:
    return {
        "id": str(c.id),
        "code": c.code,
        "type": c.type,
        "value": c.value if c.type == CouponType.PERCENT else c.value / 100,
        "min_bag": (c.min_cart_paise / 100) if c.min_cart_paise else "",
        "max_discount": (c.max_discount_paise / 100) if c.max_discount_paise else "",
        "starts_at": c.starts_at.astimezone(IST).date().isoformat(),
        "ends_at": c.ends_at.astimezone(IST).date().isoformat(),
        "usage_limit": c.usage_limit if c.usage_limit < 10_000_000 else "",
        "per_customer_limit": c.per_user_limit,
        "active": c.is_active,
        "used": c.usage_count,
    }


def _parse_bound(raw, *, end_of_day: bool) -> datetime:
    s = str(raw or "").strip()
    dt = parse_datetime(s)
    if dt is not None:
        return dt if dt.tzinfo else dt.replace(tzinfo=IST)
    d = parse_date(s)
    if d is not None:
        t = time(23, 59, 59) if end_of_day else time(0, 0, 0)
        return datetime.combine(d, t, tzinfo=IST)
    raise ValidationError({"dates": "Use YYYY-MM-DD date format."})


def _apply_coupon_payload(data: dict, coupon: Coupon | None = None) -> dict:
    code = (
        str(data.get("code") if "code" in data else (coupon.code if coupon else ""))
        .strip()
        .upper()
        .replace(" ", "")
    )
    if not code:
        raise ValidationError({"code": "Enter a coupon code."})
    clash = Coupon.objects.filter(code__iexact=code)
    if coupon:
        clash = clash.exclude(pk=coupon.pk)
    if clash.exists():
        raise ValidationError({"code": "That code already exists."})

    ctype = str(
        data.get("type") if "type" in data else (coupon.type if coupon else CouponType.PERCENT)
    )
    if ctype not in CouponType.values:
        raise ValidationError({"type": "Unknown coupon type."})

    raw_val = data.get("value", coupon.value if coupon else 0)
    if ctype == CouponType.FREE_SHIPPING:
        val_int = 0
    else:
        num = float(raw_val or 0)
        if num <= 0:
            raise ValidationError({"value": "Enter the discount value."})
        if ctype == CouponType.PERCENT and num > 100:
            raise ValidationError({"value": "A percentage cannot be above 100."})
        val_int = int(round(num)) if ctype == CouponType.PERCENT else int(round(num * 100))

    raw_min = data.get("min_bag", (coupon.min_cart_paise / 100) if coupon else 0)
    min_paise = int(round(float(raw_min or 0) * 100))

    raw_max = data.get(
        "max_discount",
        (coupon.max_discount_paise / 100) if (coupon and coupon.max_discount_paise) else None,
    )
    max_paise = int(round(float(raw_max) * 100)) if raw_max not in ("", None, 0, "0") else None

    starts_at = (
        _parse_bound(data["starts_at"], end_of_day=False)
        if "starts_at" in data
        else coupon.starts_at
    )
    ends_at = (
        _parse_bound(data["ends_at"], end_of_day=True) if "ends_at" in data else coupon.ends_at
    )
    if ends_at < starts_at:
        raise ValidationError({"ends_at": "The end date is before the start date."})

    raw_limit = data.get("usage_limit", coupon.usage_limit if coupon else "")
    usage_limit = int(raw_limit) if str(raw_limit or "").strip() not in ("", "0") else 10_000_000
    raw_per = data.get("per_customer_limit", coupon.per_user_limit if coupon else 1)
    per_user_limit = int(raw_per) if str(raw_per or "").strip() not in ("", "0") else 1000

    return {
        "code": code,
        "type": ctype,
        "value": val_int,
        "min_cart_paise": max(0, min_paise),
        "max_discount_paise": max_paise,
        "starts_at": starts_at,
        "ends_at": ends_at,
        "usage_limit": max(1, usage_limit),
        "per_user_limit": max(1, per_user_limit),
        "is_active": bool(data.get("active", coupon.is_active if coupon else True)),
    }


@api_view(["GET", "POST"])
@permission_classes([CanManageOffers])
def admin_coupons_view(request):
    """GET / POST /api/v1/admin/coupons"""
    if request.method == "POST":
        fields = _apply_coupon_payload(request.data)
        c = Coupon.objects.create(**fields)
        return Response(_serialize_admin_coupon(c), status=status.HTTP_201_CREATED)
    return Response([_serialize_admin_coupon(c) for c in Coupon.objects.order_by("-created_at")])


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([CanManageOffers])
def admin_coupon_detail_view(request, coupon_id):
    """GET / PATCH / DELETE /api/v1/admin/coupons/{id}"""
    c = Coupon.objects.filter(pk=coupon_id).first()
    if not c:
        raise NotFound("Coupon not found.")
    if request.method == "DELETE":
        if not CanDeleteOffers().has_permission(request, None):
            return Response(
                {"message": "Only the Owner can delete coupons."}, status=status.HTTP_403_FORBIDDEN
            )
        c.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    if request.method == "PATCH":
        if set(request.data.keys()) == {"active"}:
            c.is_active = bool(request.data["active"])
            c.save(update_fields=["is_active", "updated_at"])
        else:
            fields = _apply_coupon_payload(request.data, coupon=c)
            for k, v in fields.items():
                setattr(c, k, v)
            c.save()
    return Response(_serialize_admin_coupon(c))
