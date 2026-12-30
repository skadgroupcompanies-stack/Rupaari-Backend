"""Headless API views exposing Wagtail pages to Next.js storefront."""

import logging

from rest_framework import permissions, status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.accounts.roles import CONTENT_ROLES, staff_role
from apps.content.models import (
    CraftPage,
    HomePage,
    JournalPostPage,
    PolicyPage,
    SiteContentOverride,
    SiteMediaAsset,
    StoryPage,
)

logger = logging.getLogger(__name__)


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def home_content_view(request):
    """GET /api/v1/content/home"""
    home = HomePage.objects.live().first()
    if not home:
        return Response(
            {
                "hero": {
                    "headline": "Rediscover Yourself.",
                    "tagline": "Handcrafted South Indian Silk Sarees",
                    "cta_text": "Explore Sarees",
                    "cta_link": "/collections/kanjivaram-heritage",
                    "media_type": "image",
                    "media_url": None,
                    "image": None,
                    "video_url": None,
                },
                "story_snippet": "Same roots. New dreams. Tradition is the foundation, not the limit.",
            }
        )

    video_url = None
    if home.hero_video:
        try:
            video_url = home.hero_video.url
        except ValueError:
            video_url = None
    if not video_url and home.hero_video_url:
        video_url = home.hero_video_url

    image_url = home.hero_image.file.url if home.hero_image else None

    # Determine active media type: admin choice with smart fallback
    media_type = getattr(home, "hero_media_type", "image")
    if media_type == "video" and not video_url and image_url:
        media_type = "image"
    elif media_type == "image" and not image_url and video_url:
        media_type = "video"

    active_media_url = video_url if media_type == "video" else image_url

    # Strictly mutually exclusive for storefront: either video or image is returned
    return Response(
        {
            "hero": {
                "headline": home.hero_headline,
                "tagline": home.hero_tagline,
                "cta_text": home.hero_cta_text,
                "cta_link": home.hero_cta_link,
                "media_type": media_type,
                "media_url": active_media_url,
                "image": image_url if media_type == "image" else None,
                "video_url": video_url if media_type == "video" else None,
                "poster": image_url if media_type == "video" else None,
            },
            "story_snippet": home.brand_story_snippet,
        }
    )


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def page_detail_view(request, slug):
    """GET /api/v1/content/pages/{slug}"""
    # Check Story, Craft, Policy
    story = StoryPage.objects.live().filter(slug=slug).first()
    if story:
        return Response(
            {
                "title": story.title,
                "subtitle": story.subtitle,
                "body": str(story.body),
                "hero_image": story.hero_image.file.url if story.hero_image else None,
            }
        )

    craft = CraftPage.objects.live().filter(slug=slug).first()
    if craft:
        return Response(
            {
                "title": craft.title,
                "subtitle": craft.subtitle,
                "body": str(craft.body),
            }
        )

    policy = PolicyPage.objects.live().filter(slug=slug).first()
    if policy:
        return Response(
            {
                "title": policy.title,
                "body": str(policy.body),
            }
        )

    return Response(
        {"code": "not_found", "message": "Content page not found.", "details": None},
        status=status.HTTP_404_NOT_FOUND,
    )


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def journal_list_view(request):
    """GET /api/v1/content/journal"""
    posts = JournalPostPage.objects.live().order_by("-first_published_at")
    data = [
        {
            "slug": p.slug,
            "title": p.title,
            "author": p.author_name,
            "published_date": str(p.published_date),
            "reading_time_minutes": p.reading_time_minutes,
            "excerpt": p.excerpt,
            "cover_image": p.cover_image.file.url if p.cover_image else None,
        }
        for p in posts
    ]
    return Response(data)


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def journal_detail_view(request, slug):
    """GET /api/v1/content/journal/{slug}"""
    post = JournalPostPage.objects.live().filter(slug=slug).first()
    if not post:
        return Response(
            {"code": "not_found", "message": "Journal post not found.", "details": None},
            status=status.HTTP_404_NOT_FOUND,
        )

    return Response(
        {
            "slug": post.slug,
            "title": post.title,
            "author": post.author_name,
            "published_date": str(post.published_date),
            "reading_time_minutes": post.reading_time_minutes,
            "excerpt": post.excerpt,
            "body": str(post.body),
            "cover_image": post.cover_image.file.url if post.cover_image else None,
        }
    )


def _clean_site_media(raw: dict) -> dict:
    """Strips disallowed slots (e.g. favicon) and returns a safe JSON dict."""
    if not isinstance(raw, dict):
        return {}
    return {
        str(k): v
        for k, v in raw.items()
        if str(k).lower() not in ("favicon", "icon") and isinstance(v, dict)
    }


@api_view(["GET"])
@permission_classes([permissions.AllowAny])
def site_content_public_view(request):
    """GET /api/v1/content/site"""
    obj = SiteContentOverride.get_solo()
    return Response(
        {
            "media": _clean_site_media(obj.media or {}),
            "text": obj.text or {},
            "updated_at": obj.updated_at,
        }
    )


class _IsContentStaff(permissions.BasePermission):
    def has_permission(self, request, view):
        return staff_role(request.user) in CONTENT_ROLES


@api_view(["GET", "PUT"])
@permission_classes([_IsContentStaff])
@parser_classes([JSONParser])
def admin_site_content_view(request):
    """GET / PUT /api/v1/admin/site"""
    obj = SiteContentOverride.get_solo()
    if request.method == "PUT":
        media = request.data.get("media", {})
        text = request.data.get("text", {})
        if not isinstance(media, dict) or not isinstance(text, dict):
            raise ValidationError({"detail": "media and text must be objects."})
        obj.media = _clean_site_media(media)
        obj.text = {str(k): str(v) for k, v in text.items()}
        obj.save()
    return Response(
        {
            "media": _clean_site_media(obj.media or {}),
            "text": obj.text or {},
            "updated_at": obj.updated_at,
        }
    )


@api_view(["POST"])
@permission_classes([_IsContentStaff])
@parser_classes([MultiPartParser, FormParser])
def admin_site_media_upload_view(request):
    """POST /api/v1/admin/site/media — multipart upload for site images & videos (no favicon)."""
    f = request.FILES.get("file")
    kind = (request.data.get("media_type") or "image").strip().lower()
    if kind not in ("image", "video"):
        raise ValidationError({"media_type": "Only image or video uploads are supported."})
    if not f:
        raise ValidationError({"file": "Choose a file to upload."})
    ctype = (f.content_type or "").lower()
    if kind == "video":
        if not ctype.startswith("video/"):
            raise ValidationError({"file": "Choose an MP4 or WebM video file."})
        if f.size > 80 * 1024 * 1024:
            raise ValidationError({"file": "Video must be under 80 MB."})
    else:
        if not ctype.startswith("image/"):
            raise ValidationError({"file": "Choose an image file."})
        if f.size > 8 * 1024 * 1024:
            raise ValidationError({"file": "Image must be under 8 MB."})

    asset = SiteMediaAsset.objects.create(
        slot_key=str(request.data.get("slot_key") or "")[:255],
        media_type=kind,
        file=f,
    )
    return Response(
        {
            "id": asset.id,
            "url": request.build_absolute_uri(asset.file.url),
            "media_type": asset.media_type,
        },
        status=status.HTTP_201_CREATED,
    )
