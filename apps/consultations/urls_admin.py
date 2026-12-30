"""Admin REST routes for Stylist Consultation bookings."""

from django.urls import path

from apps.consultations.views_admin import admin_consultation_view, admin_consultations_view

urlpatterns = [
    path("consultations", admin_consultations_view, name="admin-api-consultations"),
    path(
        "consultations/<uuid:booking_id>",
        admin_consultation_view,
        name="admin-api-consultation-detail",
    ),
]
