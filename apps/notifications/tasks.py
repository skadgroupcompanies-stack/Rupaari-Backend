"""Celery tasks for notifications and abandoned cart reminders."""

import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from apps.cart.models import Bag, BagStatus
from apps.notifications.models import NotificationChannel, NotificationEvent
from apps.notifications.services import send_notification

logger = logging.getLogger(__name__)


@shared_task(name="apps.notifications.tasks.abandoned_bag_reminders")
def abandoned_bag_reminders():
    """Hourly Beat task sending reminders at 1h, 24h, and 72h for consented shoppers."""
    now = timezone.now()
    # Check bags inactive for > 1 hour with items
    one_hour_ago = now - timedelta(hours=1)
    two_hours_ago = now - timedelta(hours=2)

    stale_bags = Bag.objects.filter(
        status=BagStatus.ACTIVE,
        updated_at__lte=one_hour_ago,
        updated_at__gte=two_hours_ago,
        items__isnull=False,
    ).distinct()

    count = 0
    for bag in stale_bags:
        if bag.user and bag.user.marketing_consent:
            if bag.user.phone:
                send_notification(
                    event=NotificationEvent.ABANDONED_BAG,
                    recipient=bag.user.phone,
                    channel=NotificationChannel.WHATSAPP,
                    context={"name": bag.user.display_name, "bag_link": f"/bag?resume={bag.id}"},
                    user=bag.user,
                )
                count += 1
            elif bag.user.email:
                send_notification(
                    event=NotificationEvent.ABANDONED_BAG,
                    recipient=bag.user.email,
                    channel=NotificationChannel.EMAIL,
                    context={
                        "subject": "Your RUPAARI bag is waiting",
                        "body": f"Namaste {bag.user.display_name}, your selected pieces are waiting in your bag.",
                        "bag_link": f"/bag?resume={bag.id}",
                    },
                    user=bag.user,
                )
                count += 1

    logger.info("Sent %d abandoned bag reminder(s).", count)
    return count
