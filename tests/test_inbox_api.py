"""Contact form, newsletter sign-up and the staff inbox."""

import pytest
from django.contrib.auth.models import Group
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.notifications.models import ContactMessage, Subscriber


@pytest.fixture(autouse=True)
def _clean_cache():
    from django.core.cache import cache

    cache.clear()


def staff(role, phone):
    u = User.objects.create_user(phone=phone, password="Staff-pass-1", full_name=role)
    u.is_staff = True
    u.save()
    u.groups.add(Group.objects.get_or_create(name=role)[0])
    c = APIClient()
    c.force_authenticate(u)
    return c


GOOD = {"name": "Asha Rao", "email": "asha@example.com", "message": "Do you ship sarees to Dubai?"}


@pytest.mark.django_db
def test_contact_form_is_saved_and_validated():
    c = APIClient()
    bad = c.post(
        "/api/v1/contact", {"name": "A", "email": "nope", "message": "short"}, format="json"
    )
    assert bad.status_code == status.HTTP_400_BAD_REQUEST
    assert set(bad.data["details"]) == {"name", "email", "message"}
    assert ContactMessage.objects.count() == 0
    ok = c.post("/api/v1/contact", GOOD, format="json")
    assert ok.status_code == status.HTTP_201_CREATED
    m = ContactMessage.objects.get()
    assert (m.name, m.email, m.status) == ("Asha Rao", "asha@example.com", "new")


@pytest.mark.django_db
def test_newsletter_signup_saved_once_and_checked():
    c = APIClient()
    assert c.post("/api/v1/newsletter", {"email": "bad"}, format="json").status_code == 400
    assert (
        c.post("/api/v1/newsletter", {"email": "Meera@Example.com"}, format="json").status_code
        == 201
    )
    assert (
        c.post("/api/v1/newsletter", {"email": "meera@example.com"}, format="json").status_code
        == 201
    )
    assert Subscriber.objects.filter(email="meera@example.com").count() == 1


@pytest.mark.django_db
def test_forms_are_rate_limited():
    from django.core.cache import cache

    cache.clear()
    c = APIClient()
    codes = [c.post("/api/v1/contact", GOOD, format="json").status_code for _ in range(6)]
    assert codes[:5] == [201] * 5 and codes[5] == 429


@pytest.mark.django_db
def test_staff_inbox_permissions_and_updates():
    APIClient().post("/api/v1/contact", GOOD, format="json")
    APIClient().post("/api/v1/newsletter", {"email": "sub@example.com"}, format="json")
    assert APIClient().get("/api/v1/admin/messages").status_code in (401, 403)
    assert staff("Catalogue", "+919840120001").get("/api/v1/admin/messages").status_code == 403

    support = staff("Support", "+919840120002")
    rows = support.get("/api/v1/admin/messages").data["results"]
    assert rows[0]["email"] == "asha@example.com"
    upd = support.patch(
        f"/api/v1/admin/messages/{rows[0]['id']}",
        {"status": "replied", "staff_notes": "Yes, we do"},
        format="json",
    )
    assert upd.data["status"] == "replied"
    assert (
        support.patch(
            f"/api/v1/admin/messages/{rows[0]['id']}", {"status": "x"}, format="json"
        ).status_code
        == 400
    )
    assert (
        support.get("/api/v1/admin/subscribers").status_code == 403
    )  # support cannot see the mailing list

    marketing = staff("Marketing", "+919840120003")
    subs = marketing.get("/api/v1/admin/subscribers").data["results"]
    assert subs[0]["email"] == "sub@example.com"
    assert (
        marketing.post(f"/api/v1/admin/subscribers/{subs[0]['id']}/unsubscribe").status_code == 200
    )
    assert marketing.get("/api/v1/admin/subscribers").data["results"][0]["unsubscribed"] is True
