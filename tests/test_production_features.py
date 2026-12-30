"""Tests for Cloudinary storage, Brevo/Resend HTTP email, COD email OTP, cancel alerts, consultations, site content, settings, and reports."""

import httpx
import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.core.storage import CloudinaryMediaStorage
from apps.inventory.models import Inventory
from apps.notifications.models import NotificationLog
from apps.orders.models import Order, OrderItem, OrderStatus, PaymentStatus
from tests.factories import VariantFactory


@pytest.mark.django_db
def test_cloudinary_media_storage_upload_and_url(settings, monkeypatch):
    settings.CLOUDINARY_URL = "cloudinary://12345:secret_key@dlwcizaci"
    captured = {}

    class DummyResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "secure_url": "https://res.cloudinary.com/dlwcizaci/image/upload/v1700000000/rupaari/catalog/abc123.jpg",
                "resource_type": "image",
                "version": 1700000000,
                "public_id": "rupaari/catalog/abc123",
                "format": "jpg",
            }

    def fake_post(url, data=None, files=None, timeout=None):
        captured["url"] = url
        captured["data"] = data
        return DummyResp()

    monkeypatch.setattr(httpx, "post", fake_post)
    storage = CloudinaryMediaStorage()
    saved = storage.save("catalog/saree.jpg", SimpleUploadedFile("saree.jpg", b"img", "image/jpeg"))
    assert captured["url"] == "https://api.cloudinary.com/v1_1/dlwcizaci/auto/upload"
    assert captured["data"]["folder"] == "rupaari/catalog"
    assert storage.url(saved) == (
        "https://res.cloudinary.com/dlwcizaci/image/upload/v1700000000/rupaari/catalog/abc123.jpg"
    )


@pytest.mark.django_db
def test_brevo_email_otp_and_cod_email_otp_verification(settings, monkeypatch):
    settings.BREVO_API_KEY = "xkeysib-test"
    settings.RESEND_API_KEY = ""
    settings.DEFAULT_FROM_EMAIL = "RUPAARI <care@rupaari.com>"

    sent_payloads = []

    class DummyResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"messageId": "<brevo-1>"}

    def fake_post(url, headers=None, json=None, timeout=None):
        sent_payloads.append((url, headers, json))
        return DummyResp()

    monkeypatch.setattr(httpx, "post", fake_post)
    user = User.objects.create_user(
        email="codbuyer@example.com", password="silk-password-1", full_name="Kavya"
    )
    variant = VariantFactory(price_paise=250000)
    Inventory.objects.create(variant=variant, on_hand=3, reserved=0)

    client = APIClient()
    client.force_authenticate(user=user)
    cache.clear()
    otp_res = client.post(
        "/api/v1/auth/otp/request", {"email": "codbuyer@example.com"}, format="json"
    )
    assert otp_res.status_code == status.HTTP_200_OK
    assert sent_payloads[0][0] == "https://api.brevo.com/v3/smtp/email"

    order = Order.objects.create(
        order_no="RP-COD-EMAIL-1",
        user=user,
        guest_email="codbuyer@example.com",
        status=OrderStatus.PENDING_PAYMENT,
        payment_status=PaymentStatus.UNPAID,
        subtotal=250000,
        total=250000,
        shipping_address={"name": "Kavya", "phone": "+919840011223", "city": "Chennai"},
    )
    OrderItem.objects.create(
        order=order,
        variant=variant,
        title_snapshot="Kanjivaram Silk",
        sku=variant.sku,
        qty=1,
        unit_price=250000,
    )

    cod_res = client.post(
        "/api/v1/checkout/cod/otp",
        {"order_id": str(order.id), "otp": otp_res.data["debug_otp"]},
        format="json",
    )
    assert cod_res.status_code == status.HTTP_200_OK
    assert cod_res.data["status"] == "confirmed"


@pytest.mark.django_db(transaction=True)
def test_order_cancellation_sends_email_and_returns_handle_errors_cleanly():
    user = User.objects.create_user(
        email="cancel@example.com", password="silk-password-1", full_name="Meera"
    )
    variant = VariantFactory(price_paise=150000)
    Inventory.objects.create(variant=variant, on_hand=5, reserved=1)

    order = Order.objects.create(
        order_no="RP-CAN-1",
        user=user,
        guest_email="cancel@example.com",
        status=OrderStatus.CONFIRMED,
        payment_status=PaymentStatus.COD_PENDING,
        subtotal=150000,
        total=150000,
        shipping_address={"name": "Meera", "phone": "+919840099887", "city": "Bengaluru"},
    )
    item = OrderItem.objects.create(
        order=order,
        variant=variant,
        title_snapshot="Mysore Silk",
        sku=variant.sku,
        qty=1,
        unit_price=150000,
    )

    client = APIClient()
    client.force_authenticate(user=user)
    ret_err = client.post(
        f"/api/v1/orders/{order.id}/returns",
        {"item_id": str(item.id), "type": "return", "reason_code": "defective"},
        format="json",
    )
    assert ret_err.status_code == status.HTTP_400_BAD_REQUEST

    cancel_res = client.post(
        f"/api/v1/orders/{order.id}/cancel",
        {"reason": "Changed mind"},
        format="json",
    )
    assert cancel_res.status_code == status.HTTP_200_OK
    assert NotificationLog.objects.filter(
        recipient="cancel@example.com", event="order_cancelled"
    ).exists()


@pytest.mark.django_db
def test_consultation_accepts_email_and_date_slot():
    res = APIClient().post(
        "/api/v1/consultations",
        {
            "name": "Ananya",
            "contact": "ananya@example.com",
            "topic": "Bridal sarees",
            "mode": "Video call",
            "date": "2026-12-31",
            "slot": "Evening (4pm to 7pm)",
            "note": "Red bridal kanjivaram",
        },
        format="json",
    )
    assert res.status_code == status.HTTP_201_CREATED
    assert res.data["status"] == "booked"


@pytest.mark.django_db
def test_site_content_settings_and_reports_endpoints():
    owner = User.objects.create_user(
        email="owner@rupaari.com",
        password="owner-password-1",
        full_name="Owner",
        is_staff=True,
        is_superuser=True,
    )
    client = APIClient()
    client.force_authenticate(user=owner)

    # Site content ignores favicon and saves media/text globally
    put_site = client.put(
        "/api/v1/admin/site",
        {
            "media": {
                "favicon": {"image": "bad"},
                "/videos/hero2.mp4": {"video": "https://cdn.example.com/hero.mp4", "mode": "video"},
            },
            "text": {"hero.title": "Heirloom Silks."},
        },
        format="json",
    )
    assert put_site.status_code == status.HTTP_200_OK
    assert "favicon" not in put_site.data["media"]

    pub_site = APIClient().get("/api/v1/content/site")
    assert pub_site.status_code == status.HTTP_200_OK
    assert pub_site.data["text"]["hero.title"] == "Heirloom Silks."

    # Settings API updates SiteSettings
    patch_set = client.patch(
        "/api/v1/admin/settings",
        {"default_shipping_fee_paise": 15000, "cod_enabled": True},
        format="json",
    )
    assert patch_set.status_code == status.HTTP_200_OK
    assert patch_set.data["default_shipping_fee_paise"] == 15000

    pub_set = APIClient().get("/api/v1/settings")
    assert pub_set.status_code == status.HTTP_200_OK
    assert pub_set.data["default_shipping_fee_paise"] == 15000

    # Reports API
    rep = client.get("/api/v1/admin/reports?from=2026-12-01&to=2026-12-31")
    assert rep.status_code == status.HTTP_200_OK
    assert "revenue_rupees" in rep.data
    assert "by_state" in rep.data


@pytest.mark.django_db
def test_end_to_end_addresses_wishlist_coupons_and_admin_ops():
    from datetime import timedelta

    from django.utils import timezone

    from apps.consultations.models import ConsultationBooking

    owner = User.objects.create_user(
        email="owner-ops@rupaari.com",
        password="owner-password-1",
        full_name="Owner",
        is_staff=True,
        is_superuser=True,
    )
    customer = User.objects.create_user(
        email="buyer@example.com",
        password="buyer-password-1",
        full_name="Gajanand",
    )
    variant = VariantFactory(price_paise=1000000)
    Inventory.objects.create(variant=variant, on_hand=5, reserved=0)

    cust_client = APIClient()
    cust_client.force_authenticate(user=customer)

    # 1. Customer Address CRUD
    addr_res = cust_client.post(
        "/api/v1/me/addresses",
        {
            "name": "Gajanand",
            "phone": "9876543210",
            "line1": "597 Karmyogi Society",
            "line2": "Near Temple",
            "city": "Surat",
            "state": "Gujarat",
            "pincode": "394221",
            "country": "India",
            "type": "home",
        },
        format="json",
    )
    assert addr_res.status_code == status.HTTP_201_CREATED
    addr_list = cust_client.get("/api/v1/me/addresses").data
    addr_items = addr_list["results"] if isinstance(addr_list, dict) else addr_list
    assert addr_items[0]["pincode"] == "394221"

    # 2. Wishlist by slug
    wish_add = cust_client.post(
        "/api/v1/me/wishlist",
        {"product_slug": variant.product.slug},
        format="json",
    )
    assert wish_add.status_code == status.HTTP_201_CREATED
    assert cust_client.delete(f"/api/v1/me/wishlist/{variant.product.slug}").status_code == 200

    # 3. Admin coupons + public validation
    adm = APIClient()
    adm.force_authenticate(user=owner)
    cp_res = adm.post(
        "/api/v1/admin/coupons",
        {
            "code": "SILK10",
            "type": "percent",
            "value": 10,
            "min_bag": 5000,
            "max_discount": 2000,
            "starts_at": timezone.localdate().isoformat(),
            "ends_at": (timezone.localdate() + timedelta(days=10)).isoformat(),
            "usage_limit": 100,
            "per_customer_limit": 1,
            "active": True,
        },
        format="json",
    )
    assert cp_res.status_code == status.HTTP_201_CREATED
    val_res = cust_client.post(
        "/api/v1/coupons/validate",
        {"code": "SILK10", "subtotal_rupees": 10000},
        format="json",
    )
    assert val_res.status_code == status.HTTP_200_OK
    assert val_res.data["ok"] is True
    assert val_res.data["discount_rupees"] == 1000

    # 4. Admin customers, manual order, pack -> ship -> deliver, inventory ledger, consultations
    assert adm.get("/api/v1/admin/customers").status_code == status.HTTP_200_OK
    ord_res = adm.post(
        "/api/v1/admin/orders",
        {
            "email": "buyer@example.com",
            "shipping_address": {
                "name": "Gajanand",
                "phone": "9876543210",
                "line1": "597 Karmyogi Society",
                "line2": "",
                "city": "Surat",
                "state": "Gujarat",
                "pincode": "394221",
                "country": "India",
            },
            "items": [{"product_id": str(variant.product.id), "qty": 1}],
            "payment": "upi",
        },
        format="json",
    )
    assert ord_res.status_code == status.HTTP_201_CREATED
    oid = ord_res.data["id"]
    assert adm.post(f"/api/v1/admin/orders/{oid}/pack", {}, format="json").status_code == 200
    assert (
        adm.post(
            f"/api/v1/admin/orders/{oid}/ship", {"courier": "Delhivery"}, format="json"
        ).status_code
        == 200
    )
    assert (
        adm.post(f"/api/v1/admin/orders/{oid}/out-for-delivery", {}, format="json").status_code
        == 200
    )
    assert adm.post(f"/api/v1/admin/orders/{oid}/deliver", {}, format="json").status_code == 200

    mv_res = adm.post(
        "/api/v1/admin/inventory/move",
        {
            "product_id": str(variant.product.id),
            "mode": "receive",
            "qty": 2,
            "note": "Weaver restock",
        },
        format="json",
    )
    assert mv_res.status_code == status.HTTP_200_OK
    assert len(adm.get("/api/v1/admin/inventory/ledger").data) >= 1

    booking = ConsultationBooking.objects.create(
        customer_name="Meera",
        email="meera@example.com",
        occasion="Bridal",
        budget_range="₹50,000+",
    )
    c_patch = adm.patch(
        f"/api/v1/admin/consultations/{booking.id}",
        {"status": "confirmed", "notes": "Assigned stylist Kavitha"},
        format="json",
    )
    assert c_patch.status_code == status.HTTP_200_OK
    assert c_patch.data["status"] == "confirmed"
