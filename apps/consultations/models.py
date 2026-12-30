"""Stylist Consultation models (Phase 2 - Feature Flag Protected)."""

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class ConsultationStatus(models.TextChoices):
    PENDING = "pending", "Pending Confirmation"
    CONFIRMED = "confirmed", "Confirmed (Stylist Assigned)"
    COMPLETED = "completed", "Completed"
    CANCELLED = "cancelled", "Cancelled"


class ConsultationBooking(BaseModel):
    """Customer video/WhatsApp personal saree styling consultation booking."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    customer_name = models.CharField(max_length=255)
    phone = models.CharField(max_length=20, blank=True, default="")
    email = models.EmailField(blank=True)
    preferred_slot = models.DateTimeField(
        null=True, blank=True, help_text="Preferred appointment date and time"
    )
    slot_label = models.CharField(max_length=64, blank=True, default="")
    channel = models.CharField(
        max_length=32,
        choices=[
            ("whatsapp_video", "WhatsApp Video"),
            ("google_meet", "Google Meet"),
            ("phone_call", "Phone Call"),
            ("studio_visit", "Visit the Studio"),
        ],
        default="whatsapp_video",
    )
    occasion = models.CharField(
        max_length=128, help_text="e.g. Bridal Trousseau, Sister's Wedding, Festival, Office Gala"
    )
    budget_range = models.CharField(
        max_length=128, help_text="e.g. ₹25,000 - ₹50,000 or Above ₹1,00,000"
    )
    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=32, choices=ConsultationStatus.choices, default=ConsultationStatus.PENDING
    )
    assigned_stylist = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_consultations",
    )

    class Meta:
        ordering = ["-preferred_slot"]
        verbose_name = "Stylist Consultation Booking"
        verbose_name_plural = "Stylist Consultation Bookings"

    def __str__(self):
        return f"Consultation for {self.customer_name} ({self.phone}) - {self.occasion} [{self.status}]"
