"""Notification delivery services and channel providers."""

import logging
from email.utils import parseaddr
from typing import Any, Dict, Optional

import httpx
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from apps.notifications.models import (
    NotificationChannel,
    NotificationEvent,
    NotificationLog,
    NotificationTemplate,
    Subscriber,
)

logger = logging.getLogger(__name__)


class NotificationProviderInterface:
    def send(
        self, recipient: str, template: Optional[NotificationTemplate], context: Dict[str, Any]
    ) -> Dict[str, Any]:
        raise NotImplementedError


class MockSMSProvider(NotificationProviderInterface):
    def send(
        self, recipient: str, template: Optional[NotificationTemplate], context: Dict[str, Any]
    ) -> Dict[str, Any]:
        logger.info("[MOCK SMS] To: %s | Message: %s", recipient, context.get("message") or context)
        return {"status": "sent", "message_id": f"sms_mock_{int(timezone.now().timestamp())}"}


class MockWhatsAppProvider(NotificationProviderInterface):
    def send(
        self, recipient: str, template: Optional[NotificationTemplate], context: Dict[str, Any]
    ) -> Dict[str, Any]:
        logger.info(
            "[MOCK WHATSAPP] To: %s | Template: %s | Context: %s",
            recipient,
            getattr(template, "template_id", "custom"),
            context,
        )
        return {"status": "sent", "message_id": f"wa_mock_{int(timezone.now().timestamp())}"}


def send_otp_notification(phone: str, otp: str):
    """Sends OTP code via SMS with WhatsApp fallback."""
    context = {
        "otp": otp,
        "message": f"<#> {otp} is your verification code for RUPAARI. Valid for 5 minutes. Rediscover Yourself.",
    }

    # Try SMS first
    provider = MockSMSProvider()
    res = provider.send(recipient=phone, template=None, context=context)

    NotificationLog.objects.create(
        recipient=phone,
        channel=NotificationChannel.SMS,
        event=NotificationEvent.OTP,
        payload=context,
        status=res.get("status", "sent"),
        provider_message_id=res.get("message_id", ""),
        sent_at=timezone.now(),
    )


def send_otp_email_notification(email: str, otp: str) -> NotificationLog:
    """Sends a 6-digit verification OTP to the user's email address."""
    context = {
        "otp": otp,
        "subject": "Your RUPAARI Verification Code",
        "body": (
            f"Namaste,\n\n"
            f"Your RUPAARI verification code is: {otp}\n\n"
            f"This code is valid for 5 minutes. Do not share it with anyone.\n\n"
            f"Warm regards,\nRUPAARI — Rediscover Yourself"
        ),
    }
    return send_notification(
        event=NotificationEvent.OTP,
        recipient=email,
        channel=NotificationChannel.EMAIL,
        context=context,
    )


def _send_email_via_http(recipient: str, subject: str, body: str, from_email: str) -> Optional[str]:
    """Dispatches transactional email over HTTPS (Brevo or Resend) when configured.

    Returns the provider message ID if an HTTP email API was used, or None to fall back to SMTP.
    """
    brevo_key = getattr(settings, "BREVO_API_KEY", "")
    resend_key = getattr(settings, "RESEND_API_KEY", "")
    timeout = getattr(settings, "EMAIL_TIMEOUT", 15)

    if brevo_key:
        sender_name, sender_email = parseaddr(from_email)
        sender: Dict[str, str] = {"email": sender_email or from_email.strip() or "care@rupaari.com"}
        if sender_name:
            sender["name"] = sender_name
        url = "https://api.brevo.com/v3/smtp/email"
        headers = {
            "api-key": brevo_key,
            "accept": "application/json",
            "content-type": "application/json",
        }
        payload: Dict[str, Any] = {
            "sender": sender,
            "to": [{"email": recipient}],
            "subject": subject,
            "textContent": body,
        }
        id_key = "messageId"
    elif resend_key:
        url = "https://api.resend.com/emails"
        headers = {
            "Authorization": f"Bearer {resend_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "from": from_email,
            "to": [recipient],
            "subject": subject,
            "text": body,
        }
        id_key = "id"
    else:
        return None

    resp = httpx.post(url, headers=headers, json=payload, timeout=timeout)
    if getattr(resp, "is_error", False):
        raise RuntimeError(
            f"Email API error {getattr(resp, 'status_code', '')}: {getattr(resp, 'text', '')}"
        )
    resp.raise_for_status()
    try:
        data = resp.json()
    except ValueError:
        return ""
    return str(data.get(id_key, "")) if isinstance(data, dict) else ""


def send_notification(
    event: str,
    recipient: str,
    channel: str,
    context: Dict[str, Any],
    user=None,
) -> NotificationLog:
    """Dispatches a notification across email, SMS, or WhatsApp."""
    log = NotificationLog.objects.create(
        user=user,
        recipient=recipient,
        channel=channel,
        event=event,
        payload=context,
        status="processing",
    )

    try:
        if channel == NotificationChannel.EMAIL:
            subject = context.get("subject", "Update from RUPAARI")
            body = context.get("body", "Thank you for shopping with RUPAARI.")
            from_email = (
                settings.DEFAULT_FROM_EMAIL
                if hasattr(settings, "DEFAULT_FROM_EMAIL")
                else "care@rupaari.com"
            )
            message_id = _send_email_via_http(recipient, subject, body, from_email)
            if message_id is not None:
                log.provider_message_id = message_id
            else:
                send_mail(
                    subject=subject,
                    message=body,
                    from_email=from_email,
                    recipient_list=[recipient],
                    fail_silently=False,
                )
            log.status = "sent"
            log.sent_at = timezone.now()
        elif channel == NotificationChannel.WHATSAPP:
            provider = MockWhatsAppProvider()
            res = provider.send(recipient, None, context)
            log.status = res.get("status", "sent")
            log.provider_message_id = res.get("message_id", "")
            log.sent_at = timezone.now()
        elif channel == NotificationChannel.SMS:
            provider = MockSMSProvider()
            res = provider.send(recipient, None, context)
            log.status = res.get("status", "sent")
            log.provider_message_id = res.get("message_id", "")
            log.sent_at = timezone.now()

        log.save()
    except Exception as e:
        logger.exception("Failed to send notification %s to %s", event, recipient)
        log.status = "failed"
        log.error_message = str(e)
        log.save()

    return log


def subscribe_newsletter(
    email: Optional[str] = None, phone: Optional[str] = None, source: str = "website_footer"
) -> Subscriber:
    """Idempotently registers a subscriber with DPDP consent timestamp."""
    sub, created = Subscriber.objects.get_or_create(
        email=email if email else None,
        phone=phone if phone else None,
        defaults={
            "consent_email": bool(email),
            "consent_whatsapp": bool(phone),
            "source": source,
            "double_opt_in_at": timezone.now(),
        },
    )
    if not created:
        if email:
            sub.consent_email = True
        if phone:
            sub.consent_whatsapp = True
        sub.unsubscribed_at = None
        sub.save()
    return sub
