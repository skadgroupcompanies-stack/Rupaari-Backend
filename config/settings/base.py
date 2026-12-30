"""Base settings for RUPAARI e-commerce backend.
Brand: RUPAARI | Tagline: Rediscover Yourself
"""

from datetime import timedelta
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
# Read .env if it exists
env_file = BASE_DIR / ".env"
if env_file.exists():
    environ.Env.read_env(env_file)

SECRET_KEY = env(
    "SECRET_KEY", default="django-insecure-rupaari-default-secret-key-development-mode-only"
)
DEBUG = env.bool("DEBUG", default=False)

ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1", "web"])

# Application definition
DJANGO_APPS = [
    # django-unfold must be listed before django.contrib.admin
    "unfold",
    "unfold.contrib.filters",
    "unfold.contrib.forms",
    "unfold.contrib.import_export",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
]

THIRD_PARTY_APPS = [
    # REST API & Auth
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "django_filters",
    "drf_spectacular",
    # Celery
    "django_celery_beat",
    "django_celery_results",
    # Audit & Security
    "simple_history",
    "axes",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp.plugins.otp_static",
    "two_factor",
    "import_export",
    # Wagtail Headless CMS
    "wagtail.contrib.forms",
    "wagtail.contrib.redirects",
    "wagtail.embeds",
    "wagtail.sites",
    "wagtail.users",
    "wagtail.snippets",
    "wagtail.documents",
    "wagtail.images",
    "wagtail.search",
    "wagtail.admin",
    "wagtail",
    "modelcluster",
    "taggit",
]

LOCAL_APPS = [
    "apps.core.apps.CoreConfig",
    "apps.accounts.apps.AccountsConfig",
    "apps.customers.apps.CustomersConfig",
    "apps.catalog.apps.CatalogConfig",
    "apps.inventory.apps.InventoryConfig",
    "apps.pricing.apps.PricingConfig",
    "apps.cart.apps.CartConfig",
    "apps.orders.apps.OrdersConfig",
    "apps.payments.apps.PaymentsConfig",
    "apps.shipping.apps.ShippingConfig",
    "apps.returns.apps.ReturnsConfig",
    "apps.notifications.apps.NotificationsConfig",
    "apps.content.apps.ContentConfig",
    "apps.search.apps.SearchConfig",
    "apps.reviews.apps.ReviewsConfig",
    "apps.consultations.apps.ConsultationsConfig",
    "apps.reports.apps.ReportsConfig",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
    "axes.middleware.AxesMiddleware",
    "wagtail.contrib.redirects.middleware.RedirectMiddleware",
    "apps.core.middleware.AuditLogMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# Custom User Model
AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "admin:login"
LOGIN_REDIRECT_URL = "admin:index"
LOGOUT_REDIRECT_URL = "admin:login"
TWO_FACTOR_PATCH_ADMIN = False

# Authentication Backends
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# Password Hashers - Argon2 by default
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
]

# Internationalization
LANGUAGE_CODE = "en-in"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

# Static files
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Media files
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Cloudinary (optional env-driven media storage when USE_S3=False)
CLOUDINARY_URL = env("CLOUDINARY_URL", default="")
CLOUDINARY_CLOUD_NAME = env("CLOUDINARY_CLOUD_NAME", default="")
CLOUDINARY_API_KEY = env("CLOUDINARY_API_KEY", default="")
CLOUDINARY_API_SECRET = env("CLOUDINARY_API_SECRET", default="")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# CORS: headers the Next.js storefront sends in addition to the defaults
# (guest bag token and the checkout idempotency key).
from corsheaders.defaults import default_headers  # noqa: E402

CORS_ALLOW_HEADERS = (*default_headers, "x-guest-token", "idempotency-key")

# Django REST Framework
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "apps.accounts.authentication.CookieJWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticatedOrReadOnly",),
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPageNumberPagination",
    "PAGE_SIZE": 24,
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ),
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.core.exceptions.custom_exception_handler",
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
        "rest_framework.throttling.ScopedRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "60/min",
        "user": "120/min",
        "otp": "3/10min",
        "login": "10/10min",
        "checkout": "20/min",
    },
    "DEFAULT_VERSIONING_CLASS": "rest_framework.versioning.URLPathVersioning",
    "ALLOWED_VERSIONS": ["v1"],
    "DEFAULT_VERSION": "v1",
}

# SimpleJWT Settings
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=env.int("JWT_ACCESS_TOKEN_LIFETIME_MINUTES", default=15)
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env.int("JWT_REFRESH_TOKEN_LIFETIME_DAYS", default=7)),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
    "AUTH_TOKEN_CLASSES": ("rest_framework_simplejwt.tokens.AccessToken",),
    # Cookie settings for httpOnly storage
    "AUTH_COOKIE": "access_token",
    "AUTH_COOKIE_REFRESH": "refresh_token",
    "AUTH_COOKIE_DOMAIN": None,
    "AUTH_COOKIE_SECURE": not DEBUG,
    "AUTH_COOKIE_HTTP_ONLY": True,
    "AUTH_COOKIE_PATH": "/",
    # Use "None" when the shop website and this API are on different sites (for example two *.onrender.com apps).
    "AUTH_COOKIE_SAMESITE": env("AUTH_COOKIE_SAMESITE", default="Lax"),
}

# Axes Configuration (Brute Force Protection)
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=30)
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = None
AXES_VERBOSE = False

# drf-spectacular (OpenAPI 3)
SPECTACULAR_SETTINGS = {
    "TITLE": "RUPAARI API",
    "DESCRIPTION": (
        "Production REST API for RUPAARI — South Indian Silk Sarees (Rediscover Yourself).\n"
        "Authentic Kanjivaram, Mysore, Pochampally, Gadwal, Kasavu & Uppada Handloom Sarees."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    "SCHEMA_PATH_PREFIX": r"/api/v[0-9]",
    "CONTACT": {
        "name": "RUPAARI Technical Team",
        "email": "tech@rupaari.com",
    },
}

# Wagtail Configuration
WAGTAIL_SITE_NAME = "RUPAARI"
WAGTAILADMIN_BASE_URL = env("WAGTAILADMIN_BASE_URL", default="http://localhost:8000")

# Celery Base Configuration
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_TRACK_STARTED = True
CELERY_TASK_TIME_LIMIT = 30 * 60
CELERY_RESULT_EXTENDED = True
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://127.0.0.1:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default="redis://127.0.0.1:6379/0")

# RUPAARI Business & Integration Settings
OTP_PEPPER = env("OTP_PEPPER", default="rupaari_default_otp_pepper_salt_string_2026")
TWO_FACTOR_ENCRYPTION_KEY = env(
    "TWO_FACTOR_ENCRYPTION_KEY", default="01234567890123456789012345678901"
)

# Payments (Razorpay)
RAZORPAY_KEY_ID = env("RAZORPAY_KEY_ID", default="rzp_test_placeholder_key_id")
RAZORPAY_KEY_SECRET = env("RAZORPAY_KEY_SECRET", default="rzp_test_placeholder_secret")
RAZORPAY_WEBHOOK_SECRET = env("RAZORPAY_WEBHOOK_SECRET", default="rzp_whsec_placeholder_secret")
PAYMENTS_SANDBOX_MODE = env.bool("PAYMENTS_SANDBOX_MODE", default=True)

# Shipping (Shiprocket / Delhivery)
SHIPROCKET_EMAIL = env("SHIPROCKET_EMAIL", default="shipping@rupaari.com")
SHIPROCKET_PASSWORD = env("SHIPROCKET_PASSWORD", default="sandbox_password")
DELHIVERY_API_KEY = env("DELHIVERY_API_KEY", default="sandbox_delhivery_key")
SHIPPING_SANDBOX_MODE = env.bool("SHIPPING_SANDBOX_MODE", default=True)

# Communication (WhatsApp, SMS, Email)
WHATSAPP_PROVIDER = env("WHATSAPP_PROVIDER", default="mock")
WHATSAPP_API_KEY = env("WHATSAPP_API_KEY", default="mock_whatsapp_key")
WHATSAPP_PHONE_NUMBER_ID = env("WHATSAPP_PHONE_NUMBER_ID", default="100000000000001")
SMS_PROVIDER = env("SMS_PROVIDER", default="mock")
SMS_API_KEY = env("SMS_API_KEY", default="mock_sms_key")
SMS_SENDER_ID = env("SMS_SENDER_ID", default="RUPAAR")

EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=15)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="RUPAARI <care@rupaari.com>")
SERVER_EMAIL = env("SERVER_EMAIL", default="RUPAARI Alerts <alerts@rupaari.com>")
BREVO_API_KEY = env("BREVO_API_KEY", default="")
RESEND_API_KEY = env("RESEND_API_KEY", default="")

FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:3000")
FRONTEND_REVALIDATE_SECRET = env(
    "FRONTEND_REVALIDATE_SECRET", default="rupaari_revalidate_secret_key"
)

# Admin Theme: Unfold with RUPAARI Colors
UNFOLD = {
    "SITE_TITLE": "RUPAARI Admin",
    "SITE_HEADER": "RUPAARI Back Office",
    "SITE_SUBHEADER": "Rediscover Yourself — South Indian Silk Sarees",
    "SITE_URL": "/",
    "COLORS": {
        "primary": {
            "50": "250 245 242",
            "100": "246 238 226",  # Cream #F6EEE2
            "200": "237 218 198",
            "300": "217 184 145",
            "400": "176 138 78",  # Antique Gold #B08A4E
            "500": "144 32 46",
            "600": "115 24 38",
            "700": "90 21 32",  # Maroon #5A1520
            "800": "72 17 26",
            "900": "59 13 20",  # Deep Maroon #3B0D14
            "950": "36 8 12",
        },
    },
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": True,
        "navigation": [
            {
                "title": "Commerce & Orders",
                "separator": True,
                "items": [
                    {"title": "Orders", "icon": "shopping_bag", "link": "/admin/orders/order/"},
                    {
                        "title": "Payments",
                        "icon": "credit_card",
                        "link": "/admin/payments/payment/",
                    },
                    {
                        "title": "Shipments",
                        "icon": "local_shipping",
                        "link": "/admin/shipping/shipment/",
                    },
                    {
                        "title": "Returns & Exchanges",
                        "icon": "keyboard_return",
                        "link": "/admin/returns/returnrequest/",
                    },
                ],
            },
            {
                "title": "Catalogue & Stock",
                "separator": True,
                "items": [
                    {"title": "Products", "icon": "inventory_2", "link": "/admin/catalog/product/"},
                    {
                        "title": "Collections",
                        "icon": "category",
                        "link": "/admin/catalog/collection/",
                    },
                    {
                        "title": "Inventory Levels",
                        "icon": "warehouse",
                        "link": "/admin/inventory/inventory/",
                    },
                    {
                        "title": "Stock Movement Ledger",
                        "icon": "history",
                        "link": "/admin/inventory/stockmovement/",
                    },
                ],
            },
            {
                "title": "Pricing & Marketing",
                "separator": True,
                "items": [
                    {
                        "title": "Coupons & Discounts",
                        "icon": "loyalty",
                        "link": "/admin/pricing/coupon/",
                    },
                    {
                        "title": "Newsletter Subscribers",
                        "icon": "mail",
                        "link": "/admin/notifications/subscriber/",
                    },
                    {
                        "title": "Customer Reviews",
                        "icon": "rate_review",
                        "link": "/admin/reviews/review/",
                    },
                    {
                        "title": "Stylist Consultations",
                        "icon": "calendar_month",
                        "link": "/admin/consultations/consultationbooking/",
                    },
                ],
            },
            {
                "title": "Customers & Settings",
                "separator": True,
                "items": [
                    {
                        "title": "Customer Addresses",
                        "icon": "home",
                        "link": "/admin/customers/address/",
                    },
                    {"title": "User Accounts", "icon": "people", "link": "/admin/accounts/user/"},
                    {
                        "title": "Store Settings",
                        "icon": "settings",
                        "link": "/admin/core/sitesettings/",
                    },
                    {"title": "Audit Logs", "icon": "security", "link": "/admin/core/auditlog/"},
                ],
            },
        ],
    },
}
