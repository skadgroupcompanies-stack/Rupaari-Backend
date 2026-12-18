"""Back-office inbox routes, mounted under /api/v1/admin/."""

from django.urls import path

from apps.notifications.views_admin import (
    admin_message_view,
    admin_messages_view,
    admin_subscriber_unsubscribe_view,
    admin_subscribers_view,
)

urlpatterns = [
    path("messages", admin_messages_view, name="admin-api-messages"),
    path("messages/<uuid:message_id>", admin_message_view, name="admin-api-message"),
    path("subscribers", admin_subscribers_view, name="admin-api-subscribers"),
    path(
        "subscribers/<uuid:subscriber_id>/unsubscribe",
        admin_subscriber_unsubscribe_view,
        name="admin-api-subscriber-unsubscribe",
    ),
]
