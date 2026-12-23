"""Register-with-password and password-reset endpoints used by the storefront."""

import pytest
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User

PHONE = "+919840112299"


def _otp(client, phone=PHONE):
    cache.clear()
    r = client.post("/api/v1/auth/otp/request", {"phone": phone})
    assert r.status_code == status.HTTP_200_OK
    return r.data["debug_otp"]


@pytest.mark.django_db
def test_register_sets_name_password_and_signs_in():
    client = APIClient()
    otp = _otp(client)
    r = client.post(
        "/api/v1/auth/register",
        {
            "phone": PHONE,
            "otp": otp,
            "full_name": "Meera Rao",
            "password": "silk-saree-1",
            "email": "Meera@Example.com",
        },
        format="json",
    )
    assert r.status_code == status.HTTP_201_CREATED
    assert r.data["user"]["full_name"] == "Meera Rao"
    assert r.data["user"]["email"] == "meera@example.com"
    assert "access_token" in r.cookies
    assert User.objects.get(phone=PHONE).check_password("silk-saree-1")

    # the new password works for a normal login
    login = APIClient().post(
        "/api/v1/auth/login", {"phone": PHONE, "password": "silk-saree-1"}, format="json"
    )
    assert login.status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_register_refuses_wrong_otp_and_existing_account():
    client = APIClient()
    otp = _otp(client)
    bad = "000000" if otp != "000000" else "111111"
    r = client.post(
        "/api/v1/auth/register",
        {
            "phone": PHONE,
            "email": "meera.dup@example.com",
            "otp": bad,
            "full_name": "Meera Rao",
            "password": "silk-saree-1",
        },
        format="json",
    )
    assert r.status_code == status.HTTP_400_BAD_REQUEST
    assert not User.objects.filter(phone=PHONE).exists()

    otp = _otp(client)
    ok = client.post(
        "/api/v1/auth/register",
        {
            "phone": PHONE,
            "email": "meera.dup@example.com",
            "otp": otp,
            "full_name": "Meera Rao",
            "password": "silk-saree-1",
        },
        format="json",
    )
    assert ok.status_code == status.HTTP_201_CREATED

    # a second registration for the same email/number must not overwrite the account
    otp = _otp(client)
    again = client.post(
        "/api/v1/auth/register",
        {
            "phone": PHONE,
            "email": "meera.dup@example.com",
            "otp": otp,
            "full_name": "Someone Else",
            "password": "another-pass-9",
        },
        format="json",
    )
    assert again.status_code == status.HTTP_400_BAD_REQUEST
    assert User.objects.get(phone=PHONE).full_name == "Meera Rao"


@pytest.mark.django_db
def test_register_rejects_short_password():
    client = APIClient()
    otp = _otp(client)
    r = client.post(
        "/api/v1/auth/register",
        {"phone": PHONE, "otp": otp, "full_name": "Meera Rao", "password": "short"},
        format="json",
    )
    assert r.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_password_reset_with_otp():
    client = APIClient()
    user = User.objects.create_user(phone=PHONE, password="old-password-1", full_name="Meera Rao")
    otp = _otp(client)
    r = client.post(
        "/api/v1/auth/password/reset",
        {"phone": PHONE, "otp": otp, "new_password": "new-password-2"},
        format="json",
    )
    assert r.status_code == status.HTTP_200_OK
    user.refresh_from_db()
    assert user.check_password("new-password-2")
    assert not user.check_password("old-password-1")
    assert "access_token" not in r.cookies  # reset never signs anyone in


@pytest.mark.django_db
def test_password_reset_wrong_otp_and_unknown_phone():
    client = APIClient()
    User.objects.create_user(phone=PHONE, password="old-password-1")
    otp = _otp(client)
    bad = "000000" if otp != "000000" else "111111"
    r = client.post(
        "/api/v1/auth/password/reset",
        {"phone": PHONE, "otp": bad, "new_password": "new-password-2"},
        format="json",
    )
    assert r.status_code == status.HTTP_400_BAD_REQUEST
    assert User.objects.get(phone=PHONE).check_password("old-password-1")

    other = "+919840112300"
    otp = _otp(client, other)
    r = client.post(
        "/api/v1/auth/password/reset",
        {"phone": other, "otp": otp, "new_password": "new-password-2"},
        format="json",
    )
    assert r.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_email_otp_register_without_phone_and_email_login():
    from apps.notifications.models import NotificationChannel, NotificationEvent, NotificationLog

    client = APIClient()
    cache.clear()
    otp_res = client.post(
        "/api/v1/auth/otp/request", {"email": "Ananya@Example.com"}, format="json"
    )
    assert otp_res.status_code == status.HTTP_200_OK
    assert otp_res.data["channel"] == "email"
    assert otp_res.data["email"] == "ananya@example.com"
    assert NotificationLog.objects.filter(
        recipient="ananya@example.com",
        channel=NotificationChannel.EMAIL,
        event=NotificationEvent.OTP,
    ).exists()

    reg = client.post(
        "/api/v1/auth/register",
        {
            "email": "Ananya@Example.com",
            "otp": otp_res.data["debug_otp"],
            "full_name": "Ananya Rao",
            "password": "silk-saree-1",
        },
        format="json",
    )
    assert reg.status_code == status.HTTP_201_CREATED
    assert reg.data["user"]["email"] == "ananya@example.com"
    assert reg.data["user"]["phone"] is None
    assert reg.data["user"]["email_verified"] is True
    assert reg.data["user"]["role"] is None

    # A second email-only user without phone must also succeed (nullable unique phone)
    cache.clear()
    otp2 = client.post("/api/v1/auth/otp/request", {"email": "priya@example.com"}, format="json")
    reg2 = client.post(
        "/api/v1/auth/register",
        {
            "email": "priya@example.com",
            "otp": otp2.data["debug_otp"],
            "full_name": "Priya Nair",
            "password": "silk-saree-2",
        },
        format="json",
    )
    assert reg2.status_code == status.HTTP_201_CREATED
    assert reg2.data["user"]["phone"] is None

    # Customer logs in using email + password and reads /api/v1/me/
    login_client = APIClient()
    login = login_client.post(
        "/api/v1/auth/login",
        {"email": "ANANYA@example.com", "password": "silk-saree-1"},
        format="json",
    )
    assert login.status_code == status.HTTP_200_OK
    assert login.data["user"]["email"] == "ananya@example.com"

    me = login_client.get("/api/v1/me/")
    assert me.status_code == status.HTTP_200_OK
    assert me.data["email"] == "ananya@example.com"
    assert me.data["phone"] is None
    assert me.data["email_verified"] is True
    assert me.data["role"] is None


@pytest.mark.django_db
def test_register_requires_email():
    client = APIClient()
    otp = _otp(client)
    r = client.post(
        "/api/v1/auth/register",
        {"phone": PHONE, "otp": otp, "full_name": "Meera Rao", "password": "silk-saree-1"},
        format="json",
    )
    assert r.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_password_reset_with_email_otp():
    client = APIClient()
    User.objects.create_user(email="reset@example.com", password="old-password-1", full_name="Maya")
    cache.clear()
    otp_res = client.post("/api/v1/auth/otp/request", {"email": "reset@example.com"}, format="json")
    assert otp_res.status_code == status.HTTP_200_OK

    r = client.post(
        "/api/v1/auth/password/reset",
        {
            "email": "reset@example.com",
            "otp": otp_res.data["debug_otp"],
            "new_password": "new-password-2",
        },
        format="json",
    )
    assert r.status_code == status.HTTP_200_OK
    login = client.post(
        "/api/v1/auth/login",
        {"email": "reset@example.com", "password": "new-password-2"},
        format="json",
    )
    assert login.status_code == status.HTTP_200_OK


@pytest.mark.django_db
def test_email_only_user_checkout_and_cancel():
    from apps.inventory.models import Inventory
    from tests.factories import VariantFactory

    User.objects.create_user(
        email="shopper@example.com",
        password="silk-saree-1",
        full_name="Shopper",
        email_verified=True,
    )
    variant = VariantFactory(price_paise=150000)
    Inventory.objects.create(variant=variant, on_hand=5, reserved=0)

    client = APIClient()
    login = client.post(
        "/api/v1/auth/login",
        {"email": "shopper@example.com", "password": "silk-saree-1"},
        format="json",
    )
    assert login.status_code == status.HTTP_200_OK

    add = client.post("/api/v1/bag/items", {"variant_id": str(variant.id), "qty": 1}, format="json")
    assert add.status_code == status.HTTP_201_CREATED

    start = client.post(
        "/api/v1/checkout/start",
        {
            "shipping_address": {
                "name": "Shopper",
                "phone": "+919876543210",
                "line1": "12 MG Road",
                "city": "Bengaluru",
                "state": "Karnataka",
                "pincode": "560001",
                "is_cod": False,
            }
        },
        format="json",
        HTTP_IDEMPOTENCY_KEY="email-user-checkout-1",
    )
    assert start.status_code == status.HTTP_201_CREATED
    cancel = client.post(
        f"/api/v1/orders/{start.data['order_id']}/cancel",
        {"reason": "Changed mind"},
        format="json",
    )
    assert cancel.status_code == status.HTTP_200_OK
    assert cancel.data["status"] == "cancelled"
