"""Notification models for RUPAARI."""

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel


class NotificationChannel(models.TextChoices):
    EMAIL = "email", "Email"
    SMS = "sms", "SMS"
    WHATSAPP = "whatsapp", "WhatsApp"


class NotificationEvent(models.TextChoices):
    OTP = "otp", "OTP Verification"
    ORDER_CONFIRMED = "order_confirmed", "Order Confirmed"
    ORDER_PACKED = "order_packed", "Order Packed"
    ORDER_SHIPPED = "order_shipped", "Order Shipped with Tracking"
    OUT_FOR_DELIVERY = "out_for_delivery", "Out For Delivery"
    DELIVERED = "delivered", "Delivered"
    ORDER_CANCELLED = "order_cancelled", "Order Cancelled"
    CARE_GUIDE = "care_guide", "Silk Care Guide"
    REVIEW_REQUEST = "review_request", "Customer Review Request"
    ABANDONED_BAG = "abandoned_bag", "Abandoned Bag Reminder"
    BACK_IN_STOCK = "back_in_stock", "Back In Stock Alert"
    RETURN_APPROVED = "return_approved", "Return Approved"
    RETURN_REJECTED = "return_rejected", "Return Rejected"
    REFUND_ISSUED = "refund_issued", "Refund Issued"


class NotificationTemplate(BaseModel):
    """Template model per event and delivery channel."""

    event = models.CharField(max_length=64, choices=NotificationEvent.choices)
    channel = models.CharField(max_length=32, choices=NotificationChannel.choices)
    template_id = models.CharField(
        max_length=128, blank=True, help_text="DLT template ID or WhatsApp Meta template name"
    )
    subject = models.CharField(max_length=255, blank=True)
    body = models.TextField(help_text="Message text template with {{variable}} placeholders")
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = ("event", "channel")
        verbose_name = "Notification Template"
        verbose_name_plural = "Notification Templates"

    def __str__(self):
        return f"{self.get_event_display()} ({self.get_channel_display()})"


class NotificationLog(BaseModel):
    """Audit and delivery status log for transactional and marketing messages."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notifications",
    )
    recipient = models.CharField(max_length=255, db_index=True)
    channel = models.CharField(max_length=32, choices=NotificationChannel.choices)
    event = models.CharField(max_length=64, choices=NotificationEvent.choices)
    template = models.ForeignKey(
        NotificationTemplate, on_delete=models.SET_NULL, null=True, blank=True
    )
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=32, default="queued", db_index=True)
    provider_message_id = models.CharField(max_length=255, blank=True, db_index=True)
    error_message = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Notification Log"
        verbose_name_plural = "Notification Logs"

    def __str__(self):
        return f"{self.channel.upper()} to {self.recipient} [{self.status}]"


class Subscriber(BaseModel):
    """Marketing subscriber list with explicit DPDP consent tracking."""

    email = models.EmailField(unique=True, null=True, blank=True, db_index=True)
    phone = models.CharField(max_length=20, unique=True, null=True, blank=True, db_index=True)
    consent_email = models.BooleanField(default=False)
    consent_whatsapp = models.BooleanField(default=False)
    source = models.CharField(max_length=64, default="website_footer")
    double_opt_in_at = models.DateTimeField(null=True, blank=True)
    unsubscribed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Subscriber"
        verbose_name_plural = "Subscribers"

    def __str__(self):
        return self.email or self.phone or str(self.id)


class ContactStatus(models.TextChoices):
    NEW = "new", "New"
    REPLIED = "replied", "Replied"
    CLOSED = "closed", "Closed"


class ContactMessage(BaseModel):
    """A message sent from the website's Contact us form. Staff read and answer these in the admin panel."""

    name = models.CharField(max_length=120)
    email = models.EmailField(db_index=True)
    phone = models.CharField(max_length=20, blank=True)
    message = models.TextField(max_length=5000)
    status = models.CharField(
        max_length=16, choices=ContactStatus.choices, default=ContactStatus.NEW, db_index=True
    )
    staff_notes = models.TextField(blank=True)
    source = models.CharField(max_length=64, default="contact_page")
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Contact message"
        verbose_name_plural = "Contact messages"

    def __str__(self):
        return f"{self.name} <{self.email}> [{self.status}]"
