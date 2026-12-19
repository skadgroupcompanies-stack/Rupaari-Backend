"""Views for Marketing, Newsletter, and Contact Inquiries."""

from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.notifications.models import ContactMessage
from apps.notifications.services import subscribe_newsletter


def _client_ip(request) -> str:
    fwd = request.META.get("HTTP_X_FORWARDED_FOR")
    return fwd.split(",")[0].strip() if fwd else request.META.get("REMOTE_ADDR", "")


def _too_many(request, scope: str, limit: int) -> bool:
    """Allows `limit` form posts per IP every 10 minutes, so the forms cannot flood the inbox."""
    key = f"form_rate:{scope}:{_client_ip(request)}"
    try:
        n = cache.get(key, 0)
        if n >= limit:
            return True
        cache.set(key, n + 1, timeout=600)
    except Exception:  # noqa: BLE001 - if the cache is down, still accept the message
        return False
    return False


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def newsletter_subscribe_view(request):
    """POST /api/v1/newsletter"""
    email = (request.data.get("email") or "").strip().lower() or None
    phone = request.data.get("phone")
    source = str(request.data.get("source", "website_footer"))[:64]
    if email:
        try:
            validate_email(email)
        except DjangoValidationError:
            return Response(
                {
                    "code": "invalid_email",
                    "message": "Enter a valid email address.",
                    "details": None,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
    if _too_many(request, "newsletter", 10):
        return Response(
            {
                "code": "throttled",
                "message": "Too many attempts. Please try again later.",
                "details": None,
            },
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    if not email and not phone:
        return Response(
            {
                "code": "missing_contact",
                "message": "Either email or phone is required to subscribe.",
                "details": None,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    subscriber = subscribe_newsletter(email=email, phone=phone, source=source)
    return Response(
        {
            "status": "subscribed",
            "email": subscriber.email,
            "phone": subscriber.phone,
            "message": "Thank you for joining the RUPAARI circle. Welcome offer code: RUPAARI10",
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def contact_inquiry_view(request):
    """POST /api/v1/contact  (name, email, message, optional phone)"""
    name = str(request.data.get("name") or "").strip()
    email = str(request.data.get("email") or request.data.get("contact") or "").strip().lower()
    phone = str(request.data.get("phone") or "").strip()[:20]
    message = str(request.data.get("message") or "").strip()
    errors = {}
    if len(name) < 2:
        errors["name"] = "Enter your name."
    try:
        validate_email(email)
    except DjangoValidationError:
        errors["email"] = "Enter a valid email address."
    if len(message) < 10:
        errors["message"] = "Write at least 10 characters."
    if len(message) > 5000:
        errors["message"] = "Please keep your message under 5,000 characters."
    if errors:
        return Response(
            {"code": "validation_error", "message": "Please check the form.", "details": errors},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if _too_many(request, "contact", 5):
        return Response(
            {
                "code": "throttled",
                "message": "Too many messages. Please try again later.",
                "details": None,
            },
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )
    ContactMessage.objects.create(
        name=name[:120],
        email=email,
        phone=phone,
        message=message,
        ip_address=_client_ip(request) or None,
    )
    return Response(
        {
            "status": "received",
            "message": "Thank you. We have received your message and will reply by email soon.",
        },
        status=status.HTTP_201_CREATED,
    )
