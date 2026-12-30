"""Wagtail CMS page models for RUPAARI story-led content and journal."""

from django.db import models
from wagtail.admin.panels import FieldPanel, MultiFieldPanel
from wagtail.fields import RichTextField
from wagtail.models import Page


class HeroMediaType(models.TextChoices):
    IMAGE = "image", "Image"
    VIDEO = "video", "Video"


class HomePage(Page):
    """Home page editorial banners and brand narrative structure."""

    hero_headline = models.CharField(max_length=255, default="Rediscover Yourself.")
    hero_tagline = models.CharField(max_length=255, default="Handcrafted South Indian Silk Sarees")
    hero_cta_text = models.CharField(max_length=64, default="Explore Sarees")
    hero_cta_link = models.CharField(max_length=255, default="/collections/kanjivaram-heritage")
    hero_media_type = models.CharField(
        max_length=10,
        choices=HeroMediaType.choices,
        default=HeroMediaType.IMAGE,
        help_text="Select whether Hero section displays an Image or a Video",
    )
    hero_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    hero_video = models.FileField(
        upload_to="content/hero_videos/",
        null=True,
        blank=True,
        help_text="Upload high-res MP4/WebM video file for hero background loop",
    )
    hero_video_url = models.URLField(
        max_length=500,
        blank=True,
        default="",
        help_text="Direct CDN / Cloudflare Stream / MP4 video stream URL",
    )
    brand_story_snippet = models.TextField(
        default="Same roots. New dreams. Tradition is the foundation, not the limit."
    )

    content_panels = Page.content_panels + [
        MultiFieldPanel(
            [
                FieldPanel("hero_headline"),
                FieldPanel("hero_tagline"),
                FieldPanel("hero_cta_text"),
                FieldPanel("hero_cta_link"),
                FieldPanel("hero_media_type"),
                FieldPanel("hero_image"),
                FieldPanel("hero_video"),
                FieldPanel("hero_video_url"),
            ],
            heading="Hero Section",
        ),
        FieldPanel("brand_story_snippet"),
    ]

    max_count = 1


class StoryPage(Page):
    """'Our Story' heritage narrative page."""

    subtitle = models.CharField(max_length=255, default="Where Heritage Meets the Modern")
    body = RichTextField()
    hero_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    content_panels = Page.content_panels + [
        FieldPanel("subtitle"),
        FieldPanel("hero_image"),
        FieldPanel("body"),
    ]


class CraftPage(Page):
    """'Our Craft' page documenting looms, weavers, and authentic zari."""

    subtitle = models.CharField(max_length=255, default="Crafted with Intention")
    body = RichTextField()

    content_panels = Page.content_panels + [
        FieldPanel("subtitle"),
        FieldPanel("body"),
    ]


class JournalIndexPage(Page):
    """Listing page for 'Stories Beyond the Saree' editorial journal."""

    intro = models.TextField(
        blank=True, default="Stories of silk, handloom heritage, and timeless grace."
    )

    content_panels = Page.content_panels + [
        FieldPanel("intro"),
    ]

    subpage_types = ["content.JournalPostPage"]


class JournalPostPage(Page):
    """Individual journal post for SEO and customer engagement."""

    published_date = models.DateField(auto_now_add=True)
    author_name = models.CharField(max_length=120, default="RUPAARI Editorial")
    reading_time_minutes = models.PositiveIntegerField(default=5)
    excerpt = models.TextField(help_text="Short teaser for social cards and search listings")
    body = RichTextField()
    cover_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    content_panels = Page.content_panels + [
        FieldPanel("author_name"),
        FieldPanel("reading_time_minutes"),
        FieldPanel("cover_image"),
        FieldPanel("excerpt"),
        FieldPanel("body"),
    ]

    parent_page_types = ["content.JournalIndexPage"]


class PolicyPage(Page):
    """Policy and trust pages (Shipping, Returns, Care Guide, Authenticity Promise)."""

    body = RichTextField()

    content_panels = Page.content_panels + [
        FieldPanel("body"),
    ]


class SiteContentOverride(models.Model):
    """Global storefront text, picture, and video overrides edited from /admin/site."""

    singleton_id = models.IntegerField(default=1, unique=True, editable=False)
    media = models.JSONField(default=dict, blank=True)
    text = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Site Content Override"
        verbose_name_plural = "Site Content Overrides"

    @classmethod
    def get_solo(cls) -> "SiteContentOverride":
        obj, _ = cls.objects.get_or_create(singleton_id=1)
        return obj

    def save(self, *args, **kwargs):
        self.singleton_id = 1
        super().save(*args, **kwargs)


class SiteMediaAsset(models.Model):
    """Uploaded image or video stored in cloud media storage for SiteContentOverride."""

    slot_key = models.CharField(max_length=255, blank=True)
    media_type = models.CharField(max_length=20, default="image")  # image | video
    file = models.FileField(upload_to="content/site/")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
