"""Back-office inbox: contact messages and newsletter subscribers, for the admin panel."""

from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.accounts.roles import staff_role
from apps.core.pagination import StandardPageNumberPagination
from apps.notifications.models import ContactMessage, ContactStatus, Subscriber


class _Roles(permissions.BasePermission):
    allowed: set[str] = set()

    def has_permission(self, request, view):
        return staff_role(request.user) in self.allowed


class CanReadMessages(_Roles):
    allowed = {"owner", "manager", "support", "marketing"}


class CanReadSubscribers(_Roles):
    allowed = {"owner", "manager", "marketing"}


def _message(m: ContactMessage) -> dict:
    return {
        "id": str(m.id), "name": m.name, "email": m.email, "phone": m.phone, "message": m.message,
        "status": m.status, "staff_notes": m.staff_notes, "created_at": m.created_at,
    }  # fmt: skip


@api_view(["GET"])
@permission_classes([CanReadMessages])
def admin_messages_view(request):
    """GET /api/v1/admin/messages?status=new&q=..."""
    qs = ContactMessage.objects.all()
    if st := request.query_params.get("status"):
        qs = qs.filter(status=st)
    if q := request.query_params.get("q"):
        qs = (
            qs.filter(name__icontains=q)
            | qs.filter(email__icontains=q)
            | qs.filter(message__icontains=q)
        )
    paginator = StandardPageNumberPagination()
    page = paginator.paginate_queryset(qs.order_by("-created_at"), request)
    return paginator.get_paginated_response([_message(m) for m in page])


@api_view(["PATCH"])
@permission_classes([CanReadMessages])
def admin_message_view(request, message_id):
    """PATCH /api/v1/admin/messages/<id>  (status, staff_notes)"""
    m = ContactMessage.objects.filter(pk=message_id).first()
    if not m:
        raise NotFound("Message not found.")
    new_status = request.data.get("status")
    if new_status is not None:
        if new_status not in ContactStatus.values:
            return Response({"message": "Unknown status."}, status=status.HTTP_400_BAD_REQUEST)
        m.status = new_status
    if "staff_notes" in request.data:
        m.staff_notes = str(request.data["staff_notes"])[:5000]
    m.save()
    return Response(_message(m))


@api_view(["GET"])
@permission_classes([CanReadSubscribers])
def admin_subscribers_view(request):
    """GET /api/v1/admin/subscribers?q=..."""
    qs = Subscriber.objects.all()
    if q := request.query_params.get("q"):
        qs = qs.filter(email__icontains=q) | qs.filter(phone__icontains=q)
    paginator = StandardPageNumberPagination()
    page = paginator.paginate_queryset(qs.order_by("-created_at"), request)
    return paginator.get_paginated_response(
        [
            {
                "id": str(s.id), "email": s.email, "phone": s.phone, "source": s.source,
                "consent_email": s.consent_email, "consent_whatsapp": s.consent_whatsapp,
                "unsubscribed": s.unsubscribed_at is not None, "created_at": s.created_at,
            }
            for s in page
        ]
    )  # fmt: skip


@api_view(["POST"])
@permission_classes([CanReadSubscribers])
def admin_subscriber_unsubscribe_view(request, subscriber_id):
    """POST /api/v1/admin/subscribers/<id>/unsubscribe"""
    s = Subscriber.objects.filter(pk=subscriber_id).first()
    if not s:
        raise NotFound("Subscriber not found.")
    s.unsubscribed_at = timezone.now()
    s.consent_email = False
    s.consent_whatsapp = False
    s.save()
    return Response({"status": "unsubscribed"})
