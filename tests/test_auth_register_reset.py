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
        {"phone": PHONE, "otp": bad, "full_name": "Meera Rao", "password": "silk-saree-1"},
        format="json",
    )
    assert r.status_code == status.HTTP_400_BAD_REQUEST
    assert not User.objects.filter(phone=PHONE).exists()

    otp = _otp(client)
    ok = client.post(
        "/api/v1/auth/register",
        {"phone": PHONE, "otp": otp, "full_name": "Meera Rao", "password": "silk-saree-1"},
        format="json",
    )
    assert ok.status_code == status.HTTP_201_CREATED

    # a second registration for the same number must not overwrite the account
    otp = _otp(client)
    again = client.post(
        "/api/v1/auth/register",
        {"phone": PHONE, "otp": otp, "full_name": "Someone Else", "password": "another-pass-9"},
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
