"""Consultations admin registration with Unfold styling."""

from django.contrib import admin
from unfold.admin import ModelAdmin

from apps.consultations.models import ConsultationBooking


@admin.register(ConsultationBooking)
class ConsultationBookingAdmin(ModelAdmin):
    list_display = [
        "customer_name",
        "phone",
        "email",
        "occasion",
        "preferred_slot",
        "slot_label",
        "channel",
        "status",
        "assigned_stylist",
    ]
    list_filter = ["status", "channel", "occasion"]
    search_fields = ["customer_name", "phone", "email", "notes"]
