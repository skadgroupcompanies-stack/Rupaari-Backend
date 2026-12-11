"""Serializers for Catalog, Collections, Variants, and Media."""

from rest_framework import serializers

from apps.catalog.models import Collection, Media, Product, Variant


class MediaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Media
        fields = ["id", "file", "type", "color_name", "alt_text", "sort_order", "is_primary"]


class VariantSerializer(serializers.ModelSerializer):
    price_in_rupees = serializers.FloatField(read_only=True)
    mrp_in_rupees = serializers.FloatField(read_only=True)
    in_stock = serializers.SerializerMethodField()
    available_qty = serializers.SerializerMethodField()

    class Meta:
        model = Variant
        fields = [
            "id",
            "sku",
            "color_name",
            "color_hex",
            "size",
            "chest_inches",
            "mrp_paise",
            "price_paise",
            "mrp_in_rupees",
            "price_in_rupees",
            "gst_rate",
            "hsn_code",
            "barcode",
            "in_stock",
            "available_qty",
        ]

    def get_in_stock(self, obj) -> bool:
        inv = getattr(obj, "inventory", None)
        return inv.is_in_stock if inv else False

    def get_available_qty(self, obj) -> int:
        inv = getattr(obj, "inventory", None)
        return inv.available_qty if inv else 0


class CollectionSerializer(serializers.ModelSerializer):
    product_count = serializers.IntegerField(source="products.count", read_only=True)

    class Meta:
        model = Collection
        fields = [
            "id",
            "slug",
            "title",
            "story",
            "hero_media",
            "sort_order",
            "product_count",
            "seo_title",
            "seo_description",
        ]


class ProductListSerializer(serializers.ModelSerializer):
    primary_image = serializers.SerializerMethodField()
    min_price_paise = serializers.SerializerMethodField()
    min_mrp_paise = serializers.SerializerMethodField()
    is_in_stock = serializers.SerializerMethodField()
    is_one_of_one = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id",
            "slug",
            "title",
            "product_type",
            "short_line",
            "fabric",
            "fabric_category",
            "weave",
            "region",
            "style",
            "neck",
            "sleeve",
            "kurti_length",
            "primary_color",
            "secondary_color",
            "zari_type",
            "occasions",
            "weight_g",
            "silk_mark",
            "handloom_mark",
            "gi_tag",
            "stock_model",
            "is_in_stock",
            "is_one_of_one",
            "primary_image",
            "min_price_paise",
            "min_mrp_paise",
            "created_at",
        ]

    def get_primary_image(self, obj):
        # 1. Check if user filtered by color (e.g. ?color=Blue)
        request = self.context.get("request") if getattr(self, "context", None) else None
        filtered_color = request.query_params.get("color", "").strip().lower() if request else ""

        all_media = obj.media.all()
        if filtered_color:
            matched = next(
                (
                    m
                    for m in all_media
                    if m.color_name and m.color_name.lower() == filtered_color and m.type == "image"
                ),
                None,
            )
            if matched and matched.file:
                return {
                    "url": matched.file.url,
                    "alt_text": matched.alt_text,
                    "color": matched.color_name,
                }

        # 2. Fallback to default is_primary or first media
        primary = next((m for m in all_media if m.is_primary), None) or (
            all_media[0] if all_media else None
        )
        if primary and primary.file:
            return {
                "url": primary.file.url,
                "alt_text": primary.alt_text,
                "color": getattr(primary, "color_name", ""),
            }
        return None

    def get_min_price_paise(self, obj) -> int:
        variants = obj.variants.all()
        return min((v.price_paise for v in variants), default=0)

    def get_min_mrp_paise(self, obj) -> int:
        variants = obj.variants.all()
        return min((v.mrp_paise for v in variants), default=0)

    def get_is_in_stock(self, obj) -> bool:
        if obj.stock_model == "made_to_order":
            return True
        return any(hasattr(v, "inventory") and v.inventory.is_in_stock for v in obj.variants.all())

    def get_is_one_of_one(self, obj) -> bool:
        return obj.stock_model == "one_of_one"


class ProductDetailSerializer(serializers.ModelSerializer):
    media = MediaSerializer(many=True, read_only=True)
    media_by_color = serializers.SerializerMethodField()
    variants = VariantSerializer(many=True, read_only=True)
    collections = CollectionSerializer(many=True, read_only=True)
    is_in_stock = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id",
            "slug",
            "title",
            "product_type",
            "short_line",
            "description",
            "story",
            "fabric",
            "fabric_category",
            "weave",
            "region",
            "style",
            "neck",
            "sleeve",
            "kurti_length",
            "size_chart",
            "zari_type",
            "border",
            "pallu",
            "motifs",
            "occasions",
            "primary_color",
            "secondary_color",
            "weight_g",
            "length_m",
            "width_m",
            "blouse_included",
            "blouse_length_m",
            "care",
            "silk_mark",
            "handloom_mark",
            "gi_tag",
            "weaver_cluster",
            "loom_number",
            "authenticity_certificate",
            "status",
            "stock_model",
            "lead_time_days",
            "seo_title",
            "seo_description",
            "seo_keywords",
            "media",
            "media_by_color",
            "variants",
            "collections",
            "is_in_stock",
            "created_at",
        ]

    def get_media_by_color(self, obj) -> dict:
        result = {}
        for m in obj.media.all():
            c = m.color_name or "default"
            if c not in result:
                result[c] = []
            if m.file:
                result[c].append(
                    {
                        "id": str(m.id),
                        "file": m.file.url,
                        "type": m.type,
                        "color_name": m.color_name,
                        "alt_text": m.alt_text,
                        "sort_order": m.sort_order,
                        "is_primary": m.is_primary,
                    }
                )
        return result

    def get_is_in_stock(self, obj) -> bool:
        if obj.stock_model == "made_to_order":
            return True
        return any(hasattr(v, "inventory") and v.inventory.is_in_stock for v in obj.variants.all())
