"""Notifications admin registration with Unfold styling."""

from django.contrib import admin
from unfold.admin import ModelAdmin

from apps.notifications.models import (
    ContactMessage,
    NotificationLog,
    NotificationTemplate,
    Subscriber,
)


@admin.register(NotificationTemplate)
class NotificationTemplateAdmin(ModelAdmin):
    list_display = ["event", "channel", "template_id", "subject", "is_active"]
    list_filter = ["channel", "is_active"]
    search_fields = ["event", "template_id", "subject", "body"]


@admin.register(NotificationLog)
class NotificationLogAdmin(ModelAdmin):
    list_display = [
        "recipient",
        "channel",
        "event",
        "status",
        "provider_message_id",
        "created_at",
        "sent_at",
    ]
    list_filter = ["channel", "event", "status", "created_at"]
    search_fields = ["recipient", "provider_message_id", "error_message"]
    readonly_fields = [f.name for f in NotificationLog._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(Subscriber)
class SubscriberAdmin(ModelAdmin):
    list_display = [
        "email",
        "phone",
        "consent_email",
        "consent_whatsapp",
        "source",
        "created_at",
        "unsubscribed_at",
    ]
    list_filter = ["consent_email", "consent_whatsapp", "source", "created_at"]
    search_fields = ["email", "phone"]


@admin.register(ContactMessage)
class ContactMessageAdmin(ModelAdmin):
    list_display = ["name", "email", "status", "created_at"]
    list_filter = ["status", "created_at"]
    search_fields = ["name", "email", "message"]
