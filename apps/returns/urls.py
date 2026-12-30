"""URL patterns for returns."""

from django.urls import path

from apps.returns.views import (
    return_detail_view,
    return_list_view,
    return_photos_upload_view,
)

urlpatterns = [
    path("", return_list_view, name="returns-list"),
    path("<uuid:return_id>", return_detail_view, name="returns-detail"),
    path("<uuid:return_id>/photos", return_photos_upload_view, name="returns-photos"),
]
