"""Back-office consultation booking management APIs."""

from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.accounts.roles import INBOX_ROLES, roles_permission
from apps.consultations.models import ConsultationBooking, ConsultationStatus

CanManageConsultations = roles_permission(*INBOX_ROLES)


def _serialize_booking(b: ConsultationBooking) -> dict:
    return {
        "id": str(b.id),
        "customer_name": b.customer_name,
        "phone": b.phone,
        "email": b.email,
        "contact": b.email or b.phone,
        "preferred_slot": b.preferred_slot,
        "slot_label": b.slot_label,
        "channel": b.channel,
        "occasion": b.occasion,
        "budget_range": b.budget_range,
        "notes": b.notes,
        "status": b.status,
        "created_at": b.created_at,
    }


@api_view(["GET"])
@permission_classes([CanManageConsultations])
def admin_consultations_view(request):
    """GET /api/v1/admin/consultations"""
    qs = ConsultationBooking.objects.all().order_by("-created_at")
    if st := request.query_params.get("status"):
        qs = qs.filter(status=st)
    return Response([_serialize_booking(b) for b in qs])


@api_view(["PATCH"])
@permission_classes([CanManageConsultations])
def admin_consultation_view(request, booking_id):
    """PATCH /api/v1/admin/consultations/{id}"""
    b = ConsultationBooking.objects.filter(pk=booking_id).first()
    if not b:
        raise NotFound("Consultation booking not found.")
    if "status" in request.data:
        new_status = str(request.data["status"])
        if new_status not in ConsultationStatus.values:
            raise ValidationError({"status": "Invalid consultation status."})
        b.status = new_status
    if "notes" in request.data:
        b.notes = str(request.data["notes"])[:5000]
    b.save()
    return Response(_serialize_booking(b))
