"""Master v1 API router for RUPAARI."""

from django.urls import include, path

from apps.core.views import public_site_settings_view

urlpatterns = [
    # Public Store Settings
    path("settings", public_site_settings_view, name="public-site-settings"),
    # Authentication & Accounts
    path("auth/", include("apps.accounts.urls")),
    # Customer Profile, Addresses, Wishlist, DPDP
    path("me/", include("apps.customers.urls")),
    # Catalogue Browsing & Filtering
    path("", include("apps.catalog.urls")),
    # Search & Autocomplete
    path("search/", include("apps.search.urls")),
    # Shopping Bag (Cart)
    path("bag/", include("apps.cart.urls")),
    # Delivery & Pincode Serviceability
    path("delivery/", include("apps.shipping.urls_delivery")),
    # Checkout Flow
    path("checkout/", include("apps.orders.urls_checkout")),
    # Payments & Gateway Handshakes
    path("payments/", include("apps.payments.urls")),
    # Inbound Webhooks
    path("webhooks/", include("apps.payments.urls_webhooks")),
    # Customer Orders & Tracking
    path("orders/", include("apps.orders.urls")),
    # Returns, Exchanges & Store Credit
    path("returns/", include("apps.returns.urls")),
    # Marketing, Newsletter, Consultations, Contact
    path("", include("apps.notifications.urls")),
    path("consultations", include("apps.consultations.urls")),
    # Pricing & Coupons
    path("", include("apps.pricing.urls")),
    # Headless CMS Content & Journal
    path("content/", include("apps.content.urls")),
    # Back-office Staff Custom APIs
    path("admin/", include("apps.reports.urls_admin")),
    path("admin/", include("apps.catalog.urls_admin")),
    path("admin/", include("apps.inventory.urls_admin")),
    path("admin/", include("apps.orders.urls_admin")),
    path("admin/", include("apps.returns.urls_admin")),
    path("admin/", include("apps.customers.urls_admin")),
    path("admin/", include("apps.pricing.urls_admin")),
    path("admin/", include("apps.notifications.urls_admin")),
    path("admin/", include("apps.consultations.urls_admin")),
    path("admin/", include("apps.content.urls_admin")),
    path("admin/", include("apps.core.urls_admin")),
]
