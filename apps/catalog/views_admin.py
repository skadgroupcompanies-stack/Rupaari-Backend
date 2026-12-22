"""Back-office product API: what the admin panel uses to add, edit and publish products.

Everything saved here is stored in the same tables the storefront reads, so a live product
shows up on the website immediately.
"""

import uuid
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils.text import slugify
from rest_framework import permissions, serializers, status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from apps.accounts.roles import CATALOGUE_ROLES, staff_role
from apps.catalog.models import (
    Collection,
    Media,
    MediaType,
    Product,
    ProductCollection,
    ProductStatus,
    Variant,
)
from apps.core.pagination import StandardPageNumberPagination
from apps.inventory.models import Inventory
from apps.inventory.services import adjust_inventory

REASON = "Edited in the admin panel"


class IsCatalogueStaff(permissions.BasePermission):
    """Owner, Manager and Catalogue roles."""

    def has_permission(self, request, view):
        return staff_role(request.user) in CATALOGUE_ROLES


class ProductWriteSerializer(serializers.ModelSerializer):
    """The product's own fields. Variants, stock, pictures and collections are handled separately."""

    slug = serializers.SlugField(max_length=255, required=False)

    class Meta:
        model = Product
        fields = [
            "slug", "title", "product_type", "short_line", "description", "story", "status",
            "fabric", "fabric_category", "weave", "region", "zari_type", "border", "pallu",
            "motifs", "occasions", "style", "neck", "sleeve", "kurti_length", "primary_color",
            "secondary_color", "weight_g", "length_m", "blouse_included", "care", "silk_mark",
            "handloom_mark", "gi_tag", "weaver_cluster", "stock_model", "lead_time_days",
            "seo_title", "seo_description",
        ]  # fmt: skip
        extra_kwargs = {
            "short_line": {"required": False, "allow_blank": True},
            "description": {"required": False, "allow_blank": True},
            "story": {"required": False, "allow_blank": True},
            "primary_color": {"required": False, "allow_blank": True},
            "fabric": {"required": False, "allow_blank": True},
            "care": {"required": False, "allow_blank": True},
        }

    def validate_slug(self, value):
        clash = Product.all_objects.filter(slug=value)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("Another product already uses this URL slug.")
        return value

    def validate_occasions(self, value):
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            raise serializers.ValidationError("Occasions must be a list of text values.")
        return value


def _paise(value, field) -> int:
    try:
        d = Decimal(str(value))
    except (InvalidOperation, TypeError) as err:
        raise ValidationError({"variants": f"{field} must be a number."}) from err
    if d < 0:
        raise ValidationError({"variants": f"{field} cannot be negative."})
    return int((d * 100).quantize(Decimal("1")))


def _get_product(ref: str, *, for_update=False) -> Product:
    qs = Product.objects.all()
    try:
        obj = qs.filter(pk=uuid.UUID(str(ref))).first()
    except ValueError:
        obj = qs.filter(slug=ref).first()
    if not obj:
        raise NotFound("Product not found.")
    return obj


def _media_url(request, m: Media):
    return request.build_absolute_uri(m.file.url) if m.file else None


def product_data(request, p: Product) -> dict:
    """The admin view of a product: every field plus variants (with stock), pictures and collections."""
    variants = []
    for v in p.variants.all().select_related("inventory"):
        inv = getattr(v, "inventory", None)
        variants.append(
            {
                "id": str(v.id), "sku": v.sku, "color_name": v.color_name, "color_hex": v.color_hex,
                "size": v.size, "mrp": v.mrp_paise / 100, "price": v.price_paise / 100,
                "gst_rate": float(v.gst_rate), "hsn_code": v.hsn_code,
                "on_hand": inv.on_hand if inv else 0, "reserved": inv.reserved if inv else 0,
                "reorder_level": inv.reorder_level if inv else 0,
            }
        )  # fmt: skip
    media = [
        {
            "id": str(m.id), "url": _media_url(request, m), "color_name": m.color_name,
            "alt_text": m.alt_text, "sort_order": m.sort_order, "is_primary": m.is_primary,
        }
        for m in p.media.all()
    ]  # fmt: skip
    data = {f: getattr(p, f) for f in ProductWriteSerializer.Meta.fields}
    data["length_m"] = float(p.length_m) if p.length_m is not None else None
    data.update(
        id=str(p.id),
        variants=variants,
        media=media,
        collection_slugs=[c.slug for c in p.collections.all()],
        created_at=p.created_at,
        updated_at=p.updated_at,
    )
    return data


def _check_variants(raw) -> list[dict]:
    if not isinstance(raw, list):
        raise ValidationError({"variants": "Variants must be a list."})
    out, skus = [], set()
    for i, v in enumerate(raw, 1):
        if not isinstance(v, dict):
            raise ValidationError({"variants": f"Variant {i} is not valid."})
        sku = str(v.get("sku", "")).strip()
        color = str(v.get("color_name", "")).strip()
        if not sku or not color:
            raise ValidationError({"variants": f"Variant {i} needs a SKU and a colour name."})
        if sku in skus:
            raise ValidationError({"variants": f"SKU {sku} is used twice."})
        skus.add(sku)
        price = _paise(v.get("price", 0), "Price")
        mrp = _paise(v.get("mrp") or v.get("price", 0), "MRP")
        on_hand = v.get("on_hand", 0)
        if not isinstance(on_hand, int) or on_hand < 0:
            raise ValidationError({"variants": f"Stock for {sku} must be a whole number."})
        out.append(
            {
                "sku": sku, "color_name": color, "color_hex": str(v.get("color_hex") or "")[:7],
                "size": str(v.get("size") or ""), "price_paise": price, "mrp_paise": max(mrp, price),
                "gst_rate": v.get("gst_rate"), "hsn_code": str(v.get("hsn_code") or ""),
                "on_hand": on_hand, "reorder_level": int(v.get("reorder_level") or 0),
            }
        )  # fmt: skip
    return out


def _sync_variants(product: Product, variants: list[dict], actor):
    existing = {v.sku: v for v in Variant.all_objects.filter(product=product)}
    keep = set()
    for spec in variants:
        v = existing.get(spec["sku"])
        if v is None:
            if Variant.all_objects.filter(sku=spec["sku"]).exists():
                raise ValidationError(
                    {"variants": f"SKU {spec['sku']} is used by another product."}
                )
            v = Variant(product=product, sku=spec["sku"])
        v.deleted_at = None
        v.color_name = spec["color_name"]
        if spec["color_hex"]:
            v.color_hex = spec["color_hex"]
        v.size = spec["size"]
        v.price_paise, v.mrp_paise = spec["price_paise"], spec["mrp_paise"]
        if spec["gst_rate"] not in (None, ""):
            v.gst_rate = spec["gst_rate"]
        if spec["hsn_code"]:
            v.hsn_code = spec["hsn_code"]
        v.save()
        keep.add(v.sku)
        inv, _ = Inventory.objects.get_or_create(variant=v, defaults={"on_hand": 0})
        inv.reorder_level = spec["reorder_level"]
        inv.save(update_fields=["reorder_level", "updated_at"])
        if inv.on_hand != spec["on_hand"]:
            try:
                adjust_inventory(
                    variant_id=v.id, new_on_hand=spec["on_hand"], reason=REASON, actor=actor
                )
            except ValueError as e:
                raise ValidationError({"variants": f"{spec['sku']}: {e}"}) from e
    for sku, v in existing.items():
        if sku not in keep and v.deleted_at is None:
            # Never delete a colour/size that customers already ordered; just stop selling it.
            Inventory.objects.filter(variant=v).update(on_hand=0, reserved=0)
            v.sku = f"{v.sku}-del-{uuid.uuid4().hex[:6]}"[:64]  # free the SKU for reuse
            v.save(update_fields=["sku", "updated_at"])
            v.delete()


def _sync_collections(product: Product, slugs):
    if slugs is None:
        return
    wanted = list(Collection.objects.filter(slug__in=slugs))
    ProductCollection.objects.filter(product=product).exclude(collection__in=wanted).delete()
    for pos, c in enumerate(wanted):
        ProductCollection.objects.get_or_create(
            product=product, collection=c, defaults={"position": pos}
        )


def _check_publishable(product: Product):
    problems = []
    if not product.title.strip():
        problems.append("a title")
    if not product.variants.filter(price_paise__gt=0).exists():
        problems.append("at least one colour/size with a price")
    if not product.media.filter(type=MediaType.IMAGE).exists():
        problems.append("at least one picture")
    if problems:
        raise ValidationError({"status": "To publish, add " + ", ".join(problems) + "."})


@transaction.atomic
def _save(request, data: dict, product: Product | None):
    partial = product is not None
    ser = ProductWriteSerializer(product, data=data, partial=partial)
    ser.is_valid(raise_exception=True)
    variants = _check_variants(data["variants"]) if "variants" in data else None
    product = ser.save()
    if not product.slug:
        product.slug = slugify(product.title)
        product.save(update_fields=["slug"])
    if variants is not None:
        _sync_variants(product, variants, request.user)
    if "collection_slugs" in data:
        _sync_collections(product, data["collection_slugs"])
    if product.status == ProductStatus.LIVE:
        _check_publishable(product)
    return product


@api_view(["GET", "POST"])
@permission_classes([IsCatalogueStaff])
@parser_classes([JSONParser])
def admin_products_view(request):
    """GET /api/v1/admin/products (all statuses) · POST creates a product."""
    if request.method == "POST":
        product = _save(request, request.data, None)
        return Response(product_data(request, product), status=status.HTTP_201_CREATED)

    qs = Product.objects.all().prefetch_related("variants", "media", "collections")
    if st := request.query_params.get("status"):
        qs = qs.filter(status=st)
    if q := request.query_params.get("q"):
        qs = qs.filter(title__icontains=q)
    paginator = StandardPageNumberPagination()
    page = paginator.paginate_queryset(qs, request)
    return paginator.get_paginated_response([product_data(request, p) for p in page])


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsCatalogueStaff])
@parser_classes([JSONParser])
def admin_product_view(request, ref):
    """GET / PATCH / DELETE /api/v1/admin/products/<id or slug>"""
    product = _get_product(ref)
    if request.method == "GET":
        return Response(product_data(request, product))
    if request.method == "PATCH":
        product = _save(request, request.data, product)
        return Response(product_data(request, product))
    if staff_role(request.user) != "owner":
        return Response(
            {"message": "Only the Owner can delete a product."}, status=status.HTTP_403_FORBIDDEN
        )
    with transaction.atomic():
        # free the slug and SKUs so the same names can be used again
        suffix = uuid.uuid4().hex[:6]
        product.slug = f"{product.slug}-deleted-{suffix}"[:255]
        product.status = ProductStatus.ARCHIVED
        product.save(update_fields=["slug", "status", "updated_at"])
        for v in product.variants.all():
            v.sku = f"{v.sku}-del-{suffix}"[:64]
            v.save(update_fields=["sku", "updated_at"])
            v.delete()
        product.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
@permission_classes([IsCatalogueStaff])
@parser_classes([MultiPartParser, FormParser])
def admin_product_media_view(request, ref):
    """POST /api/v1/admin/products/<id>/media  (multipart: file, alt_text, color_name, is_primary, sort_order)"""
    product = _get_product(ref)
    f = request.FILES.get("file")
    if not f:
        raise ValidationError({"file": "Choose an image to upload."})
    if not (f.content_type or "").startswith("image/"):
        raise ValidationError({"file": "Only image files can be uploaded."})
    if f.size > 8 * 1024 * 1024:
        raise ValidationError({"file": "Images must be under 8 MB."})
    is_primary = str(request.data.get("is_primary", "")).lower() in ("1", "true", "yes")
    color = (request.data.get("color_name") or "").strip()
    with transaction.atomic():
        if is_primary:
            product.media.filter(color_name=color).update(is_primary=False)
        m = Media.objects.create(
            product=product,
            file=f,
            type=MediaType.IMAGE,
            color_name=color,
            alt_text=(request.data.get("alt_text") or "").strip()
            or f"{product.title}{' in ' + color if color else ''}",
            sort_order=int(request.data.get("sort_order") or 0),
            is_primary=is_primary,
        )
    return Response(
        {
            "id": str(m.id), "url": _media_url(request, m), "color_name": m.color_name,
            "alt_text": m.alt_text, "sort_order": m.sort_order, "is_primary": m.is_primary,
        },
        status=status.HTTP_201_CREATED,
    )  # fmt: skip


@api_view(["PATCH", "DELETE"])
@permission_classes([IsCatalogueStaff])
@parser_classes([JSONParser])
def admin_media_view(request, media_id):
    """PATCH (alt_text, sort_order, is_primary, color_name) / DELETE /api/v1/admin/media/<id>"""
    m = Media.objects.filter(pk=media_id).first()
    if not m:
        raise NotFound("Picture not found.")
    if request.method == "DELETE":
        m.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
    d = request.data
    if "alt_text" in d:
        m.alt_text = str(d["alt_text"])[:255] or m.alt_text
    if "sort_order" in d:
        m.sort_order = int(d["sort_order"])
    if "color_name" in d:
        m.color_name = str(d["color_name"])[:64]
    if "is_primary" in d:
        m.is_primary = bool(d["is_primary"])
        if m.is_primary:
            Media.objects.filter(product=m.product, color_name=m.color_name).exclude(
                pk=m.pk
            ).update(is_primary=False)
    m.save()
    return Response(
        {
            "id": str(m.id), "url": _media_url(request, m), "color_name": m.color_name,
            "alt_text": m.alt_text, "sort_order": m.sort_order, "is_primary": m.is_primary,
        }
    )  # fmt: skip


# ---------------------------------------------------------------------------
# Collections
# ---------------------------------------------------------------------------

CATEGORIES = {"sarees", "kurtis", "gift-craft"}
TONES = {"wine", "burgundy", "gold", "taupe", "ivory"}


def _get_collection(ref: str) -> Collection:
    qs = Collection.objects.all()
    try:
        obj = qs.filter(pk=uuid.UUID(str(ref))).first()
    except ValueError:
        obj = qs.filter(slug=ref).first()
    if not obj:
        raise NotFound("Collection not found.")
    return obj


def collection_data(request, c: Collection) -> dict:
    return {
        "id": str(c.id), "slug": c.slug, "title": c.title, "story": c.story,
        "hero_url": request.build_absolute_uri(c.hero_media.url) if c.hero_media else None,
        "sort_order": c.sort_order, "is_active": c.is_active, "category": c.category or "sarees",
        "tone": c.tone or "burgundy", "seo_title": c.seo_title, "seo_description": c.seo_description,
        "product_ids": [str(m.product_id) for m in c.product_memberships.order_by("position")],
    }  # fmt: skip


@transaction.atomic
def _save_collection(request, data: dict, c: Collection | None) -> Collection:
    creating = c is None
    c = c or Collection()
    if creating or "title" in data:
        title = str(data.get("title", "")).strip()
        if len(title) < 2:
            raise ValidationError({"title": "Give the collection a name."})
        c.title = title[:255]
    if "slug" in data or creating:
        slug = slugify(str(data.get("slug") or c.title))[:120]
        if not slug:
            raise ValidationError({"slug": "The URL name cannot be empty."})
        clash = Collection.all_objects.filter(slug=slug).exclude(pk=c.pk)
        if clash.exists():
            raise ValidationError({"slug": "Another collection already uses this name."})
        c.slug = slug
    if "story" in data:
        c.story = str(data["story"])
    if "is_active" in data:
        c.is_active = bool(data["is_active"])
    if "sort_order" in data:
        c.sort_order = max(0, int(data["sort_order"]))
    if "seo_title" in data:
        c.seo_title = str(data["seo_title"])[:255]
    if "seo_description" in data:
        c.seo_description = str(data["seo_description"])
    if "category" in data:
        if data["category"] not in CATEGORIES:
            raise ValidationError({"category": "Unknown category."})
        c.category = data["category"]
    if "tone" in data:
        if data["tone"] not in TONES:
            raise ValidationError({"tone": "Unknown colour."})
        c.tone = data["tone"]
    if data.get("remove_hero") and c.hero_media:
        c.hero_media.delete(save=False)
        c.hero_media = None
    c.save()
    if "product_ids" in data:
        ids = data["product_ids"]
        if not isinstance(ids, list):
            raise ValidationError({"product_ids": "Products must be a list."})
        products = {
            str(p.id): p for p in Product.objects.filter(pk__in=[i for i in ids if _is_uuid(i)])
        }
        ProductCollection.objects.filter(collection=c).exclude(
            product__in=products.values()
        ).delete()
        for pos, pid in enumerate(i for i in ids if i in products):
            pc, _ = ProductCollection.objects.get_or_create(
                product=products[pid], collection=c, defaults={"position": pos}
            )
            if pc.position != pos:
                pc.position = pos
                pc.save(update_fields=["position", "updated_at"])
    return c


def _is_uuid(value) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


@api_view(["GET", "POST"])
@permission_classes([IsCatalogueStaff])
@parser_classes([JSONParser])
def admin_collections_view(request):
    """GET /api/v1/admin/collections (active and inactive) · POST creates one."""
    if request.method == "POST":
        c = _save_collection(request, request.data, None)
        return Response(collection_data(request, c), status=status.HTTP_201_CREATED)
    qs = Collection.objects.all().order_by("sort_order", "title")
    return Response([collection_data(request, c) for c in qs])


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsCatalogueStaff])
@parser_classes([JSONParser])
def admin_collection_view(request, ref):
    """GET / PATCH / DELETE /api/v1/admin/collections/<slug or id>"""
    c = _get_collection(ref)
    if request.method == "GET":
        return Response(collection_data(request, c))
    if request.method == "PATCH":
        c = _save_collection(request, request.data, c)
        return Response(collection_data(request, c))
    if staff_role(request.user) not in {"owner", "manager"}:
        return Response(
            {"message": "Only the Owner or a Manager can delete a collection."},
            status=status.HTTP_403_FORBIDDEN,
        )
    with transaction.atomic():
        c.slug = f"{c.slug}-deleted-{uuid.uuid4().hex[:6]}"[:120]
        c.is_active = False
        c.save(update_fields=["slug", "is_active", "updated_at"])
        c.delete()  # products stay; only the grouping goes
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
@permission_classes([IsCatalogueStaff])
@parser_classes([MultiPartParser, FormParser])
def admin_collection_hero_view(request, ref):
    """POST /api/v1/admin/collections/<slug or id>/hero  (multipart: file)"""
    c = _get_collection(ref)
    f = request.FILES.get("file")
    if not f or not (f.content_type or "").startswith("image/"):
        raise ValidationError({"file": "Choose an image to upload."})
    if f.size > 8 * 1024 * 1024:
        raise ValidationError({"file": "Images must be under 8 MB."})
    c.hero_media = f
    c.save()
    return Response(collection_data(request, c))
