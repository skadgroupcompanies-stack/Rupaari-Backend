"""Catalog models: Collections, Products, Variants, and Media for RUPAARI."""

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.text import slugify
from simple_history.models import HistoricalRecords

from apps.core.models import BaseModel


class Collection(BaseModel):
    """Saree collections (e.g. Kanjivaram Heritage, Mysore Silk, Bridal Edit)."""

    slug = models.SlugField(max_length=120, unique=True)
    title = models.CharField(max_length=255)
    story = models.TextField(
        blank=True, help_text="Editorial narrative describing the weave heritage"
    )
    hero_media = models.ImageField(upload_to="collections/", blank=True, null=True)
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    # What the collection holds (sarees, kurtis, gift-craft) and the colour shown when it has no picture
    category = models.CharField(max_length=20, default="sarees", blank=True)
    tone = models.CharField(max_length=20, default="burgundy", blank=True)

    # SEO
    seo_title = models.CharField(max_length=255, blank=True)
    seo_description = models.TextField(blank=True)

    class Meta:
        ordering = ["sort_order", "title"]
        verbose_name = "Collection"
        verbose_name_plural = "Collections"

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)
        super().save(*args, **kwargs)


class ProductType(models.TextChoices):
    SAREE = "saree", "Saree"
    KURTI = "kurti", "Kurti"


class ProductSize(models.TextChoices):
    XS = "XS", "XS (32 in)"
    S = "S", "S (34 in)"
    M = "M", "M (36 in)"
    L = "L", "L (38 in)"
    XL = "XL", "XL (40 in)"
    XXL = "XXL", "XXL (42 in)"
    XXXL = "XXXL", "XXXL (44 in)"
    THREE_XL = "3XL", "3XL (44 in Plus Size)"
    FREE_SIZE = "FREE_SIZE", "Free Size"
    REGULAR = "REGULAR", "Regular Size"
    PLUS_SIZE = "PLUS_SIZE", "Plus Size"
    CUSTOM = "CUSTOM", "Custom / Tailored"


class FabricCategory(models.TextChoices):
    COTTON = "cotton", "Cotton"
    SILK = "silk", "Silk"
    RAYON = "rayon", "Rayon"
    GEORGETTE = "georgette", "Georgette"
    CHIFFON = "chiffon", "Chiffon"
    CREPE = "crepe", "Crepe"
    MUSLIN = "muslin", "Muslin"
    MODAL = "modal", "Modal"
    LINEN = "linen", "Linen"
    VELVET = "velvet", "Velvet"
    ORGANZA = "organza", "Organza"
    SATIN = "satin", "Satin"
    JACQUARD = "jacquard", "Jacquard"
    POLYESTER = "polyester", "Polyester"


class NeckStyle(models.TextChoices):
    ROUND = "round", "Round Neck"
    V_NECK = "v_neck", "V Neck"
    SQUARE = "square", "Square Neck"
    BOAT = "boat", "Boat Neck"
    MANDARIN = "mandarin", "Mandarin / Collar Neck"
    SWEETHEART = "sweetheart", "Sweetheart Neck"
    KEYHOLE = "keyhole", "Keyhole Neck"
    NOTCH = "notch", "Notch Neck"
    HIGH_NECK = "high_neck", "High Neck"
    ANGRAKHA = "angrakha", "Angrakha Neck"
    POTLI_BUTTON = "potli_button", "Potli Button Neck"
    SLIT_NECK = "slit_neck", "Slit Neck"
    EMBROIDERED = "embroidered", "Embroidered Neck"
    COWL = "cowl", "Cowl Neck"
    SCOOP = "scoop", "Scoop Neck"
    OTHER = "other", "Other"


class SleeveType(models.TextChoices):
    SLEEVELESS = "sleeveless", "Sleeveless"
    CAP = "cap", "Cap Sleeves"
    SHORT = "short", "Short Sleeves"
    HALF = "half", "Half Sleeves"
    ELBOW = "elbow", "Elbow Sleeves"
    THREE_FOURTH = "3_4_sleeves", "3/4 Sleeves"
    FULL = "full", "Full Sleeves"
    PUFF = "puff", "Puff Sleeves"
    BELL = "bell", "Bell Sleeves"
    BISHOP = "bishop", "Bishop Sleeves"
    BALLOON = "balloon", "Balloon Sleeves"
    FLARED = "flared", "Flared Sleeves"
    COLD_SHOULDER = "cold_shoulder", "Cold Shoulder"
    CAPE = "cape", "Cape Sleeves"
    OTHER = "other", "Other"


class KurtiStyle(models.TextChoices):
    ANARKALI = "anarkali", "Anarkali"
    A_LINE = "a-line", "A-Line"
    STRAIGHT = "straight", "Straight Cut"
    KAFTAN = "kaftan", "Kaftan"
    PEPLUM = "peplum", "Peplum"
    CHIKANKARI = "chikankari", "Chikankari"
    JACKET_CAPE = "jacket-cape", "Jacket or Cape"
    CORSET = "corset", "Corset Style"
    TUNIC = "tunic", "Tunic Style"
    ANGRAKHA_ANARKALI = "angrakha-anarkali", "Angrakha Anarkali"


class KurtiLength(models.TextChoices):
    CROPPED = "cropped", "Cropped Length"
    SHORT = "short", "Short Kurti (30–32 in)"
    HIP = "hip", "Hip Length (32–34 in)"
    KNEE = "knee", "Knee Length (40–42 in)"
    BELOW_KNEE = "below_knee", "Below Knee (42–44 in)"
    BELOW_KNEE_HYPHEN = "below-knee", "Below Knee Length (42–44 in)"
    CALF = "calf", "Calf Length (44–46 in)"
    ANKLE = "ankle", "Ankle Length (48–52 in)"
    FLOOR = "floor", "Floor Length (54–60 in)"
    HIGH_LOW = "high-low", "High-Low Length"
    ASYMMETRIC = "asymmetric", "Asymmetric Length"
    LAYERED = "layered", "Layered Length"
    SLIT = "slit", "Slit Style"


class ZariType(models.TextChoices):
    REAL = "real", "Pure / Real Zari (Silver & Gold wire)"
    TESTED = "tested", "Tested Zari (Copper electroplated)"
    IMITATION = "imitation", "Imitation / Metallic Zari"


class ProductStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    LIVE = "live", "Live on Storefront"
    ARCHIVED = "archived", "Archived"


class StockModel(models.TextChoices):
    ONE_OF_ONE = "one_of_one", "One-of-One Heritage Piece"
    MULTI = "multi", "Ready Stock Multiple"
    MADE_TO_ORDER = "made_to_order", "Made to Order (3-6 Weeks)"


class Product(BaseModel):
    """The master product model supporting Saree Heritage and Ready-to-Wear Kurtis."""

    product_type = models.CharField(
        max_length=32,
        choices=ProductType.choices,
        default=ProductType.SAREE,
        db_index=True,
        help_text="Product category: saree or kurti",
    )
    slug = models.SlugField(max_length=255, unique=True)
    title = models.CharField(max_length=255, db_index=True)
    short_line = models.CharField(
        max_length=255, help_text="One poetic sentence capturing the essence"
    )
    description = models.TextField()
    story = models.TextField(help_text="Artisan story, loom history, and motif meanings")

    # Material & Weave attributes (Shared & Saree)
    fabric = models.CharField(max_length=100, default="Pure Mulberry Silk")
    fabric_category = models.CharField(
        max_length=64,
        choices=FabricCategory.choices,
        blank=True,
        default="",
        db_index=True,
        help_text="Primary fabric category for filter navigation",
    )
    weave = models.CharField(
        max_length=100,
        blank=True,
        default="",
        db_index=True,
        help_text="e.g. Kanjivaram Korvai, Mysore Crepe, Pochampally Ikat",
    )
    region = models.CharField(
        max_length=100,
        blank=True,
        default="",
        db_index=True,
        help_text="e.g. Kanchipuram, Mysore, Pochampally, Gadwal, Kerala",
    )
    zari_type = models.CharField(
        max_length=32, choices=ZariType.choices, blank=True, default=ZariType.REAL
    )
    border = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="e.g. Temple border, contrast korvai border",
    )
    pallu = models.CharField(
        max_length=255, blank=True, default="", help_text="e.g. Heavy zari pallu with floral jaal"
    )
    motifs = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="e.g. Mayil (Peacock), Rudraksham, Chakram, Yali",
    )
    occasions = models.JSONField(
        default=list,
        help_text="List of occasions: wedding, bridal, festive, puja, daily_wear, office_wear",
    )

    # Kurti & Ready-to-Wear Design Attributes
    style = models.CharField(
        max_length=64,
        choices=KurtiStyle.choices,
        blank=True,
        default="",
        db_index=True,
        help_text="Kurti cut / silhouette style (e.g. Anarkali, A-Line, Straight Cut)",
    )
    neck = models.CharField(
        max_length=64,
        choices=NeckStyle.choices,
        blank=True,
        default="",
        db_index=True,
        help_text="Neckline design style for kurtis",
    )
    sleeve = models.CharField(
        max_length=64,
        choices=SleeveType.choices,
        blank=True,
        default="",
        db_index=True,
        help_text="Sleeve cut and length for kurtis",
    )
    kurti_length = models.CharField(
        max_length=64,
        choices=KurtiLength.choices,
        blank=True,
        default="",
        db_index=True,
        help_text="Garment length profile (Short, Knee, Calf, Ankle)",
    )
    size_chart = models.JSONField(
        default=dict,
        blank=True,
        help_text="Standardized size chart map: {'M': {'bust': 36, 'waist': 32, 'length': 42}}",
    )

    # Dimensions & drape
    primary_color = models.CharField(max_length=64, db_index=True)
    secondary_color = models.CharField(max_length=64, blank=True, default="")
    weight_g = models.PositiveIntegerField(
        null=True, blank=True, help_text="Weight in grams, e.g. 750 for sarees, 300 for kurtis"
    )
    length_m = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
        default=6.20,
        help_text="Saree length in meters",
    )
    width_m = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
        default=1.20,
        help_text="Saree width in meters",
    )
    blouse_included = models.BooleanField(default=True)
    blouse_length_m = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        null=True,
        blank=True,
        default=0.80,
        help_text="Blouse piece length in meters",
    )
    care = models.TextField(
        default="Dry clean only. Store wrapped in pure unbleached muslin/cotton cloth. Change folds every 4-6 months."
    )

    # Authenticity & Craft marks
    silk_mark = models.BooleanField(default=True, help_text="Silk Mark certified pure natural silk")
    handloom_mark = models.BooleanField(
        default=True, help_text="Handloom Mark certified authentic handwoven craft"
    )
    gi_tag = models.BooleanField(
        default=False, help_text="Geographical Indication (GI) certified cluster"
    )
    weaver_cluster = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="e.g. Pillaiyarpalayam Weaver Cooperative, Kanchipuram",
    )
    loom_number = models.CharField(
        max_length=64, blank=True, default="", help_text="Individual master loom or weaver batch ID"
    )
    authenticity_certificate = models.BooleanField(default=True)

    # Commercial & Lifecycle
    status = models.CharField(
        max_length=20, choices=ProductStatus.choices, default=ProductStatus.DRAFT, db_index=True
    )
    stock_model = models.CharField(
        max_length=20, choices=StockModel.choices, default=StockModel.ONE_OF_ONE
    )
    lead_time_days = models.PositiveIntegerField(
        default=0, help_text="Lead time in days for made-to-order sarees"
    )

    # SEO fields
    seo_title = models.CharField(max_length=255, blank=True, default="")
    seo_description = models.TextField(blank=True, default="")
    seo_keywords = models.CharField(max_length=255, blank=True, default="")

    # Collections M2M
    collections = models.ManyToManyField(
        Collection, through="ProductCollection", related_name="products", blank=True
    )

    history = HistoricalRecords()

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Product"
        verbose_name_plural = "Products"
        indexes = [
            models.Index(fields=["slug", "status"]),
            models.Index(fields=["status", "created_at"]),
            models.Index(fields=["product_type", "status"]),
            models.Index(fields=["weave", "region"]),
        ]

    def __str__(self):
        return f"{self.title} ({self.get_status_display()})"

    def clean(self):
        """Publish validation rule: Cannot go Live without mandatory commercial, physical, and media assets."""
        if self.status == ProductStatus.LIVE:
            if not self.title or not self.title.strip():
                raise ValidationError({"title": "Live products must have a title."})
            if self.product_type == ProductType.SAREE:
                if not self.weight_g or self.weight_g <= 0:
                    raise ValidationError(
                        {"weight_g": "Live sarees must specify physical weight in grams."}
                    )
            elif self.product_type == ProductType.KURTI:
                if not self.fabric and not self.fabric_category:
                    raise ValidationError(
                        {"fabric": "Live kurtis must specify fabric or fabric category."}
                    )

            # Check variants and price
            if self.pk:
                variants = self.variants.all()
                if not variants.exists():
                    raise ValidationError(
                        {"status": "A product cannot go Live without at least one variant."}
                    )
                if any(v.price_paise <= 0 for v in variants):
                    raise ValidationError(
                        {"status": "All variants must have a valid selling price > 0."}
                    )

                # Check media (must have >= 4 images with alt_text)
                media_count = self.media.filter(type="image").count()
                if media_count < 4:
                    raise ValidationError(
                        {
                            "status": f"A product requires at least 4 photos before publishing live (currently {media_count})."
                        }
                    )
                missing_alt = self.media.filter(
                    models.Q(alt_text__isnull=True) | models.Q(alt_text="")
                ).count()
                if missing_alt > 0:
                    raise ValidationError(
                        {"status": f"{missing_alt} image(s) are missing required alt text."}
                    )

                # Check stock for ready stock items
                if self.stock_model != StockModel.MADE_TO_ORDER:
                    has_stock = any(
                        hasattr(v, "inventory") and (v.inventory.on_hand - v.inventory.reserved) > 0
                        for v in variants
                    )
                    if not has_stock:
                        raise ValidationError(
                            {
                                "status": "Cannot publish live: ready stock items must have inventory on hand > 0."
                            }
                        )

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)
        super().save(*args, **kwargs)


class ProductCollection(BaseModel):
    """Ordered M2M association between Product and Collection."""

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="collection_memberships"
    )
    collection = models.ForeignKey(
        Collection, on_delete=models.CASCADE, related_name="product_memberships"
    )
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "-created_at"]
        unique_together = ("product", "collection")
        verbose_name = "Product Collection Membership"
        verbose_name_plural = "Product Collection Memberships"

    def __str__(self):
        return f"{self.product.title} in {self.collection.title} (pos {self.position})"


COLOR_HEX_MAP = {
    # Reds & Maroons (Traditional & Bridal)
    "red": "#C0392B",
    "crimson": "#990000",
    "maroon": "#5A1520",
    "arakku": "#7B1113",
    "carmine": "#960018",
    "wine": "#722F37",
    "burgundy": "#800020",
    "cherry": "#DE3163",
    "ruby": "#E0115F",
    "scarlet": "#FF2400",
    "vermilion": "#E34234",
    "sindoor": "#E23D28",
    "kumkum": "#8B0000",
    "brick red": "#CB4154",
    "rosewood": "#65000B",
    "oxblood": "#4A0404",
    # Pinks & Magentas
    "pink": "#EC4899",
    "pastel pink": "#F8BBD0",
    "baby pink": "#F4C2C2",
    "rose": "#FF007F",
    "dusty rose": "#DCAE96",
    "blush": "#DE5D83",
    "fuchsia": "#FF00FF",
    "magenta": "#BE185D",
    "rani": "#DB2777",
    "gulabi": "#E75480",
    "hot pink": "#FF69B4",
    "coral": "#F87171",
    "peach": "#FFDAB9",
    "salmon": "#FA8072",
    # Blues & Indigos
    "blue": "#1E3A8A",
    "indigo": "#1A365D",
    "navy": "#0F172A",
    "peacock blue": "#0E7490",
    "peacock": "#0E7490",
    "royal blue": "#1D4ED8",
    "sky blue": "#38BDF8",
    "baby blue": "#89CFF0",
    "powder blue": "#B0E0E6",
    "ice blue": "#D0F0FD",
    "cobalt": "#0047AB",
    "sapphire": "#0F52BA",
    "midnight blue": "#191970",
    "ocean blue": "#0077BE",
    "steel blue": "#4682B4",
    "cerulean": "#007BA7",
    "turquoise": "#40E0D0",
    "teal": "#008080",
    "cyan": "#00FFFF",
    "aqua": "#00FFFF",
    # Greens & Olives
    "green": "#15803D",
    "emerald": "#0F5132",
    "forest green": "#14532D",
    "forest": "#14532D",
    "bottle green": "#004225",
    "sage": "#84A98C",
    "mint": "#6EE7B7",
    "olive green": "#556B2F",
    "olive": "#556B2F",
    "mehendi": "#606830",
    "pista": "#93C572",
    "pistachio": "#93C572",
    "parrot green": "#48B02C",
    "kili pachai": "#48B02C",
    "moss green": "#8A9A5B",
    "sea green": "#2E8B57",
    "jade": "#00A86B",
    "lime": "#84CC16",
    "chartreuse": "#7FFF00",
    # Yellows, Oranges & Golds
    "yellow": "#EAB308",
    "mustard": "#E5A93C",
    "lemon": "#FFF44F",
    "canary": "#FFEF00",
    "haldi": "#FFC000",
    "gold": "#B08A4E",
    "golden": "#D4AF37",
    "antique gold": "#B59410",
    "zari": "#C5A059",
    "orange": "#EA580C",
    "rust": "#9A3412",
    "tangerine": "#F28500",
    "apricot": "#FBCEB1",
    "ochre": "#CC7722",
    "amber": "#FFBF00",
    "saffron": "#FF9933",
    "kesari": "#F88379",
    "copper": "#B87333",
    "bronze": "#CD7F32",
    "terracotta": "#E2725B",
    # Purples, Violets & Lilacs
    "purple": "#7E22CE",
    "lavender": "#A78BFA",
    "violet": "#6D28D9",
    "lilac": "#C8A2C8",
    "mauve": "#E0B0FF",
    "plum": "#581845",
    "jamun": "#4A154B",
    "eggplant": "#614051",
    "aubergine": "#3D0735",
    "amethyst": "#9966CC",
    "orchid": "#DA70D6",
    # Neutrals, Whites, Creams & Browns
    "white": "#FFFFFF",
    "pure white": "#FFFFFF",
    "off-white": "#FDFBF7",
    "cream": "#FEF3C7",
    "ivory": "#FFFFF0",
    "pearl": "#EAE0D5",
    "milky white": "#FDFFF5",
    "kasavu": "#FAF0E6",
    "beige": "#D6D3D1",
    "sand": "#C2B280",
    "tan": "#C19A6B",
    "khaki": "#C3B091",
    "camel": "#C19A6B",
    "brown": "#78350F",
    "coffee": "#6F4E37",
    "chocolate": "#3D1C02",
    "taupe": "#483C32",
    "nude": "#E3BC9A",
    "black": "#18181B",
    "jet black": "#000000",
    "charcoal": "#36454F",
    "grey": "#71717A",
    "gray": "#71717A",
    "slate": "#64748B",
    "silver": "#E2E8F0",
}


def resolve_color_hex(color_name: str, default: str = "#5A1520") -> str:
    """Return matching hex code by scanning color name keywords."""
    if not color_name:
        return default
    name_lower = color_name.lower().strip()
    # Check exact match first
    if name_lower in COLOR_HEX_MAP:
        return COLOR_HEX_MAP[name_lower]
    # Check longest (most specific) keyword match first
    for key in sorted(COLOR_HEX_MAP.keys(), key=len, reverse=True):
        if key in name_lower:
            return COLOR_HEX_MAP[key]
    return default


class Variant(BaseModel):
    """SKU-level variant representing a purchasable unit (Saree piece or Kurti size)."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    sku = models.CharField(max_length=64, unique=True, db_index=True)
    color_name = models.CharField(max_length=64)
    color_hex = models.CharField(max_length=7, default="#5A1520")
    size = models.CharField(
        max_length=16,
        choices=ProductSize.choices,
        blank=True,
        default="",
        db_index=True,
        help_text="Standard size for apparel (e.g. S, M, L, XL)",
    )
    chest_inches = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Garment bust/chest measurement in inches (e.g. 36)",
    )
    mrp_paise = models.PositiveIntegerField(help_text="Maximum Retail Price in paise")
    price_paise = models.PositiveIntegerField(help_text="Discounted/Selling price in paise")
    gst_rate = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=5.00,
        help_text="GST percentage rate, e.g. 5.00 or 12.00",
    )
    hsn_code = models.CharField(
        max_length=32, default="5007", help_text="HSN code: 5007 for sarees, 6204 for kurtis"
    )
    barcode = models.CharField(max_length=64, blank=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Variant"
        verbose_name_plural = "Variants"
        indexes = [
            models.Index(fields=["sku"]),
            models.Index(fields=["product", "size"]),
        ]

    def __str__(self):
        size_label = f" ({self.size})" if self.size else ""
        return f"{self.sku} - {self.product.title} [{self.color_name}{size_label}]"

    def save(self, *args, **kwargs):
        # Auto-determine HSN and GST for Kurtis
        if (
            hasattr(self, "product")
            and self.product
            and getattr(self.product, "product_type", None) == ProductType.KURTI
        ):
            if not self.hsn_code or self.hsn_code == "5007":
                self.hsn_code = "6204"
            if self.price_paise > 100000:
                self.gst_rate = 12.00
            else:
                self.gst_rate = 5.00

        # Auto-map color_hex from color_name if color_hex is default or blank
        if self.color_name and (not self.color_hex or self.color_hex == "#5A1520"):
            self.color_hex = resolve_color_hex(self.color_name, default=self.color_hex or "#5A1520")

        super().save(*args, **kwargs)

    @property
    def price_in_rupees(self) -> float:
        return self.price_paise / 100.0

    @property
    def mrp_in_rupees(self) -> float:
        return self.mrp_paise / 100.0


class MediaType(models.TextChoices):
    IMAGE = "image", "Image"
    VIDEO = "video", "Video"


class Media(BaseModel):
    """Product photo or video asset with mandatory alt text for accessibility & SEO."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="media")
    file = models.FileField(upload_to="catalog/media/", blank=True, null=True)
    type = models.CharField(max_length=10, choices=MediaType.choices, default=MediaType.IMAGE)
    color_name = models.CharField(
        max_length=64,
        blank=True,
        default="",
        db_index=True,
        help_text="Specific color variant tag (e.g. Red, Blue, Indigo) for dynamic gallery and card filter switching",
    )
    alt_text = models.CharField(
        max_length=255, help_text="Accessibility & SEO alt text describing the saree detail"
    )
    sort_order = models.PositiveIntegerField(default=0)
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ["sort_order", "created_at"]
        verbose_name = "Product Media"
        verbose_name_plural = "Product Media"

    def __str__(self):
        return f"{self.type.upper()} for {self.product.title} - {self.alt_text[:30]}"

    def clean(self):
        if not self.alt_text or not self.alt_text.strip():
            raise ValidationError({"alt_text": "Alt text is mandatory for all media."})

    def save(self, *args, **kwargs):
        self.full_clean()
        if self.is_primary:
            Media.objects.filter(product=self.product, is_primary=True).exclude(pk=self.pk).update(
                is_primary=False
            )
        super().save(*args, **kwargs)
