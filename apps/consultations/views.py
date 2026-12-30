"""Views for Personal Saree Stylist Consultation booking."""

from datetime import datetime
from zoneinfo import ZoneInfo

from django.utils.dateparse import parse_datetime
from rest_framework import permissions, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from apps.consultations.models import ConsultationBooking

IST = ZoneInfo("Asia/Kolkata")
CHANNEL_MAP = {
    "video call": "whatsapp_video",
    "whatsapp_video": "whatsapp_video",
    "google_meet": "google_meet",
    "phone call": "phone_call",
    "phone_call": "phone_call",
    "visit the studio": "studio_visit",
    "studio_visit": "studio_visit",
}


def _parse_slot_datetime(data) -> tuple:
    raw = data.get("preferred_slot")
    if raw:
        dt = parse_datetime(str(raw))
        if dt is not None:
            return dt, ""
    date_str = str(data.get("date") or "").strip()
    slot_str = str(data.get("slot") or "").strip()
    if date_str:
        hour = 10
        low = slot_str.lower()
        if "afternoon" in low or "1pm" in low:
            hour = 13
        elif "evening" in low or "4pm" in low:
            hour = 16
        try:
            dt = datetime.strptime(date_str, "%Y-%m-%d").replace(hour=hour, minute=0, tzinfo=IST)
            return dt, slot_str[:64]
        except ValueError:
            pass
    return None, slot_str[:64]


@api_view(["POST"])
@permission_classes([permissions.AllowAny])
def consultation_booking_view(request):
    """POST /api/v1/consultations"""
    user = request.user if request.user.is_authenticated else None
    data = request.data

    name = str(data.get("name") or data.get("customer_name") or "").strip()
    contact = str(data.get("contact") or "").strip()
    phone = str(data.get("phone") or "").strip()
    email = str(data.get("email") or "").strip()

    if contact:
        if "@" in contact and not email:
            email = contact
        elif not phone:
            phone = contact

    if user:
        if not email and user.email:
            email = user.email
        if not phone and user.phone:
            phone = user.phone

    if not name or (not phone and not email):
        return Response(
            {
                "code": "missing_fields",
                "message": "Name and either an email or phone number are required.",
                "details": None,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    preferred_slot, slot_label = _parse_slot_datetime(data)
    occasion = str(data.get("occasion") or data.get("topic") or "Wedding / Festive")[:128]
    budget_range = str(data.get("budget_range") or "₹25,000 - ₹50,000")[:128]
    raw_mode = str(data.get("channel") or data.get("mode") or "whatsapp_video").strip().lower()
    channel = CHANNEL_MAP.get(raw_mode, "whatsapp_video")

    booking = ConsultationBooking.objects.create(
        user=user,
        customer_name=name,
        phone=phone[:20],
        email=email,
        preferred_slot=preferred_slot,
        slot_label=slot_label,
        channel=channel,
        occasion=occasion,
        budget_range=budget_range,
        notes=str(data.get("notes") or data.get("note") or ""),
    )

    return Response(
        {
            "status": "booked",
            "booking_id": str(booking.id),
            "message": "Your styling consultation request is received. Our saree curator will confirm your appointment shortly.",
        },
        status=status.HTTP_201_CREATED,
    )
