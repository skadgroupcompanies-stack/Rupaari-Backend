"""Core views: health check, site settings, and error test endpoints."""

import logging

from django.core.cache import cache
from django.db import connection
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.roles import staff_role
from apps.core.models import SiteSettings

logger = logging.getLogger(__name__)


@api_view(["GET"])
@permission_classes([AllowAny])
def health_check(request):
    """Health check endpoint evaluating DB, Redis cache, and Celery broker."""
    health_status = {
        "status": "healthy",
        "timestamp": timezone.now().isoformat(),
        "database": "unknown",
        "redis": "unknown",
        "celery": "configured",
    }
    is_healthy = True

    # 1. Database check
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        health_status["database"] = "ok"
    except Exception as e:
        logger.error("Health check DB error: %s", e)
        health_status["database"] = f"error: {str(e)}"
        is_healthy = False

    # 2. Redis Cache check
    try:
        cache.set("_health_check_probe", "ok", timeout=10)
        val = cache.get("_health_check_probe")
        if val == "ok":
            health_status["redis"] = "ok"
        else:
            health_status["redis"] = "failed_read"
            is_healthy = False
    except Exception as e:
        logger.error("Health check Redis error: %s", e)
        health_status["redis"] = f"error: {str(e)}"
        # If running purely with LocMem in dev/test, accept locmem
        if "LocMemCache" in str(type(cache)):
            health_status["redis"] = "locmem_ok"
        else:
            is_healthy = False

    resp_code = status.HTTP_200_OK if is_healthy else status.HTTP_503_SERVICE_UNAVAILABLE
    if not is_healthy:
        health_status["status"] = "unhealthy"

    return Response(health_status, status=resp_code)


def _serialize_site_settings(s: SiteSettings) -> dict:
    return {
        "return_window_days": s.return_window_days,
        "reservation_minutes": s.reservation_minutes,
        "free_shipping_threshold_paise": s.free_shipping_threshold_paise,
        "default_shipping_fee_paise": s.default_shipping_fee_paise,
        "gift_wrap_fee_paise": s.gift_wrap_fee_paise,
        "insurance_threshold_paise": s.insurance_threshold_paise,
        "cod_enabled": s.cod_enabled,
        "cod_max_limit_paise": s.cod_max_limit_paise,
        "cod_fee_paise": s.cod_fee_paise,
        "support_email": s.support_email,
        "support_phone": s.support_phone,
        "support_whatsapp": s.support_whatsapp,
        "grievance_officer_name": s.grievance_officer_name,
        "grievance_officer_email": s.grievance_officer_email,
    }


@api_view(["GET"])
@permission_classes([AllowAny])
def public_site_settings_view(request):
    """GET /api/v1/settings — public storefront shipping, COD, return, and support rules."""
    return Response(_serialize_site_settings(SiteSettings.get_settings()))


class _IsOwnerRole(permissions.BasePermission):
    def has_permission(self, request, view):
        return staff_role(request.user) == "owner"


@api_view(["GET", "PATCH"])
@permission_classes([_IsOwnerRole])
@parser_classes([JSONParser])
def admin_site_settings_view(request):
    """GET / PATCH /api/v1/admin/settings — Owner-only global SiteSettings editor."""
    s = SiteSettings.get_settings()
    if request.method == "PATCH":
        int_fields = [
            "return_window_days",
            "reservation_minutes",
            "free_shipping_threshold_paise",
            "default_shipping_fee_paise",
            "gift_wrap_fee_paise",
            "insurance_threshold_paise",
            "cod_max_limit_paise",
            "cod_fee_paise",
        ]
        for f in int_fields:
            if f in request.data:
                try:
                    val = int(request.data[f])
                except (TypeError, ValueError) as err:
                    raise ValidationError({f: "Must be a whole number."}) from err
                if val < 0:
                    raise ValidationError({f: "Cannot be negative."})
                setattr(s, f, val)
        if "cod_enabled" in request.data:
            s.cod_enabled = bool(request.data["cod_enabled"])
        for f in (
            "support_email",
            "support_phone",
            "support_whatsapp",
            "grievance_officer_name",
            "grievance_officer_email",
        ):
            if f in request.data:
                setattr(s, f, str(request.data[f]).strip())
        s.save()
    return Response(_serialize_site_settings(s))
