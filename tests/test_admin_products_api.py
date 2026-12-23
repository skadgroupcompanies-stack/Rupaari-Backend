"""Back-office product API: what is saved in the admin panel appears on the storefront."""

import base64

import pytest
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.inventory.models import Inventory

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def staff(role, phone, email):
    u = User.objects.create_user(phone=phone, password="Staff-pass-1", full_name=role, email=email)
    u.is_staff = True
    u.save()
    u.groups.add(Group.objects.get_or_create(name=role)[0])
    return u


def client_for(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def payload(**over):
    base = {
        "title": "Test Kanjivaram",
        "slug": "test-kanjivaram",
        "product_type": "saree",
        "short_line": "A line",
        "description": "Desc",
        "status": "draft",
        "weave": "Kanjivaram",
        "primary_color": "Red",
        "weight_g": 700,
        "occasions": ["wedding", "diwali"],
        "stock_model": "multi",
        "collection_slugs": [],
        "variants": [
            {"sku": "TK-RED", "color_name": "Red", "price": 12500, "mrp": 15000, "on_hand": 3},
            {"sku": "TK-BLUE", "color_name": "Blue", "price": 12500, "on_hand": 0},
        ],
    }
    base.update(over)
    return base


@pytest.mark.django_db
def test_staff_email_login_returns_role_and_customers_have_null_role():
    staff("Catalogue", "+919840100001", "cat@rupaari.example")
    User.objects.create_user(phone="+919840100002", password="Cust-pass-1", email="c@example.com")
    ok = APIClient().post(
        "/api/v1/auth/login",
        {"email": "cat@rupaari.example", "password": "Staff-pass-1"},
        format="json",
    )
    assert ok.status_code == status.HTTP_200_OK
    assert ok.data["user"]["role"] == "catalogue"
    cust_client = APIClient()
    cust = cust_client.post(
        "/api/v1/auth/login", {"email": "c@example.com", "password": "Cust-pass-1"}, format="json"
    )
    assert cust.status_code == status.HTTP_200_OK
    assert cust.data["user"]["role"] is None
    assert cust_client.get("/api/v1/admin/products").status_code == 403
    none = APIClient().post("/api/v1/auth/login", {"password": "x"}, format="json")
    assert none.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_admin_login_optional_and_strict_role_verification():
    staff("Catalogue", "+919840100011", "cat.role@rupaari.example")
    User.objects.create_user(
        phone="+919840100012", password="Cust-pass-1", email="cust.role@example.com"
    )

    # 1. No role selected -> succeeds and returns the user's actual role automatically
    no_role = APIClient().post(
        "/api/v1/auth/login",
        {"email": "cat.role@rupaari.example", "password": "Staff-pass-1"},
        format="json",
    )
    assert no_role.status_code == status.HTTP_200_OK
    assert no_role.data["user"]["role"] == "catalogue"

    # 2. Matching role selected -> succeeds
    right_role = APIClient().post(
        "/api/v1/auth/login",
        {"email": "cat.role@rupaari.example", "password": "Staff-pass-1", "role": "catalogue"},
        format="json",
    )
    assert right_role.status_code == status.HTTP_200_OK
    assert right_role.data["user"]["role"] == "catalogue"

    # 3. Wrong role selected for staff account -> rejected with 401
    wrong_role = APIClient().post(
        "/api/v1/auth/login",
        {"email": "cat.role@rupaari.example", "password": "Staff-pass-1", "role": "owner"},
        format="json",
    )
    assert wrong_role.status_code == status.HTTP_401_UNAUTHORIZED

    # 4. Customer trying to log in with a selected admin role -> rejected with 401
    cust_as_owner = APIClient().post(
        "/api/v1/auth/login",
        {"email": "cust.role@example.com", "password": "Cust-pass-1", "role": "owner"},
        format="json",
    )
    assert cust_as_owner.status_code == status.HTTP_401_UNAUTHORIZED

    # 5. Passing role with phone instead of email -> 400 (email strictly required with role)
    phone_with_role = APIClient().post(
        "/api/v1/auth/login",
        {"phone": "+919840100011", "password": "Staff-pass-1", "role": "catalogue"},
        format="json",
    )
    assert phone_with_role.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_only_catalogue_roles_can_use_the_product_api():
    anon = APIClient().get("/api/v1/admin/products")
    assert anon.status_code in (401, 403)
    customer = User.objects.create_user(phone="+919840100003", password="Cust-pass-1")
    assert client_for(customer).get("/api/v1/admin/products").status_code == 403
    support = staff("Support", "+919840100004", "s@rupaari.example")
    assert client_for(support).get("/api/v1/admin/products").status_code == 403
    cat = staff("Catalogue", "+919840100005", "c2@rupaari.example")
    assert client_for(cat).get("/api/v1/admin/products").status_code == 200


@pytest.mark.django_db
def test_create_publish_and_show_on_storefront():
    c = client_for(staff("Catalogue", "+919840100006", "c3@rupaari.example"))
    r = c.post("/api/v1/admin/products", payload(), format="json")
    assert r.status_code == 201, r.data
    pid = r.data["id"]
    assert len(r.data["variants"]) == 2
    assert Inventory.objects.get(variant__sku="TK-RED").on_hand == 3

    # a draft is not on the storefront
    assert APIClient().get("/api/v1/products/test-kanjivaram").status_code == 404

    # cannot go live without a picture
    no_pic = c.patch(f"/api/v1/admin/products/{pid}", {"status": "live"}, format="json")
    assert no_pic.status_code == 400

    up = c.post(
        f"/api/v1/admin/products/{pid}/media",
        {
            "file": SimpleUploadedFile("a.png", PNG, content_type="image/png"),
            "is_primary": "true",
            "color_name": "Red",
        },
        format="multipart",
    )
    assert up.status_code == 201, up.data
    assert up.data["url"].startswith("http")

    live = c.patch(f"/api/v1/admin/products/{pid}", {"status": "live"}, format="json")
    assert live.status_code == 200, live.data

    pub = APIClient().get("/api/v1/products/test-kanjivaram")
    assert pub.status_code == 200
    assert pub.data["title"] == "Test Kanjivaram"
    listing = APIClient().get("/api/v1/products?page_size=100")
    assert "test-kanjivaram" in [p["slug"] for p in listing.data["results"]]

    # stock edit
    edit = c.patch(
        f"/api/v1/admin/products/{pid}",
        {"variants": [{"sku": "TK-RED", "color_name": "Red", "price": 11000, "on_hand": 7}]},
        format="json",
    )
    assert edit.status_code == 200, edit.data
    assert Inventory.objects.get(variant__sku="TK-RED").on_hand == 7
    assert [v["sku"] for v in edit.data["variants"]] == ["TK-RED"]  # the Blue colour was removed
    rows = APIClient().get("/api/v1/products?page_size=100").data["results"]
    mine = next(p for p in rows if p["slug"] == "test-kanjivaram")
    assert mine["min_price_paise"] == 1100000


@pytest.mark.django_db
def test_validation_and_unique_slug():
    c = client_for(staff("Manager", "+919840100007", "m@rupaari.example"))
    assert c.post("/api/v1/admin/products", payload(), format="json").status_code == 201
    dup = c.post(
        "/api/v1/admin/products",
        payload(variants=[{"sku": "X1", "color_name": "Red", "price": 1}]),
        format="json",
    )
    assert dup.status_code == 400  # slug already used
    same_sku = c.post("/api/v1/admin/products", payload(slug="other", title="Other"), format="json")
    assert same_sku.status_code == 400  # SKU TK-RED is already used by another product
    bad_choice = c.post(
        "/api/v1/admin/products",
        payload(slug="x2", title="X2", product_type="shoe", variants=[]),
        format="json",
    )
    assert bad_choice.status_code == 400
    bad_price = c.post(
        "/api/v1/admin/products",
        payload(
            slug="x3", title="X3", variants=[{"sku": "X3", "color_name": "Red", "price": "abc"}]
        ),
        format="json",
    )
    assert bad_price.status_code == 400


@pytest.mark.django_db
def test_only_owner_can_delete_and_name_can_be_reused():
    owner = client_for(staff("Owner", "+919840100008", "o@rupaari.example"))
    manager = client_for(staff("Manager", "+919840100009", "m2@rupaari.example"))
    pid = owner.post("/api/v1/admin/products", payload(), format="json").data["id"]
    assert manager.delete(f"/api/v1/admin/products/{pid}").status_code == 403
    assert owner.delete(f"/api/v1/admin/products/{pid}").status_code == 204
    assert owner.get(f"/api/v1/admin/products/{pid}").status_code == 404
    again = owner.post("/api/v1/admin/products", payload(), format="json")
    assert again.status_code == 201, again.data


@pytest.mark.django_db
def test_removed_colour_sku_can_be_used_again():
    c = client_for(staff("Catalogue", "+919840100010", "c4@rupaari.example"))
    pid = c.post("/api/v1/admin/products", payload(), format="json").data["id"]
    only_red = [{"sku": "TK-RED", "color_name": "Red", "price": 12500, "on_hand": 3}]
    assert (
        c.patch(f"/api/v1/admin/products/{pid}", {"variants": only_red}, format="json").status_code
        == 200
    )
    back = only_red + [{"sku": "TK-BLUE", "color_name": "Blue", "price": 12500, "on_hand": 2}]
    r = c.patch(f"/api/v1/admin/products/{pid}", {"variants": back}, format="json")
    assert r.status_code == 200, r.data
    assert {v["sku"] for v in r.data["variants"]} == {"TK-RED", "TK-BLUE"}


@pytest.mark.django_db
def test_me_returns_role_for_staff_and_null_for_customers():
    assert (
        client_for(staff("Support", "+919840100020", "s2@rupaari.example"))
        .get("/api/v1/me/")
        .data["role"]
        == "support"
    )
    customer = User.objects.create_user(phone="+919840100021", password="Cust-pass-1")
    assert client_for(customer).get("/api/v1/me/").data["role"] is None


@pytest.mark.django_db
def test_collections_create_edit_reorder_and_delete():
    c = client_for(staff("Catalogue", "+919840100030", "c5@rupaari.example"))
    owner = client_for(staff("Owner", "+919840100031", "o2@rupaari.example"))
    pid = c.post("/api/v1/admin/products", payload(), format="json").data["id"]

    made = c.post(
        "/api/v1/admin/collections",
        {
            "title": "Bridal Edit",
            "story": "For the big day",
            "is_active": False,
            "category": "kurtis",
            "tone": "gold",
        },
        format="json",
    )
    assert made.status_code == 201, made.data
    assert made.data["slug"] == "bridal-edit" and made.data["category"] == "kurtis"
    assert (
        c.post("/api/v1/admin/collections", {"title": "Bridal Edit"}, format="json").status_code
        == 400
    )
    assert (
        c.post(
            "/api/v1/admin/collections", {"title": "X", "tone": "neon"}, format="json"
        ).status_code
        == 400
    )

    # inactive collections are in the admin list but not on the storefront
    assert [x["slug"] for x in c.get("/api/v1/admin/collections").data] == ["bridal-edit"]
    assert "bridal-edit" not in [
        x["slug"] for x in APIClient().get("/api/v1/collections").data["results"]
    ]

    upd = c.patch(
        "/api/v1/admin/collections/bridal-edit",
        {"is_active": True, "product_ids": [pid], "title": "Bridal Edition", "sort_order": 3},
        format="json",
    )
    assert (
        upd.status_code == 200 and upd.data["product_ids"] == [pid] and upd.data["sort_order"] == 3
    )
    assert "bridal-edit" in [
        x["slug"] for x in APIClient().get("/api/v1/collections").data["results"]
    ]

    up = c.post(
        "/api/v1/admin/collections/bridal-edit/hero",
        {"file": SimpleUploadedFile("h.png", PNG, content_type="image/png")},
        format="multipart",
    )
    assert up.status_code == 200 and up.data["hero_url"].startswith("http")
    gone = c.patch("/api/v1/admin/collections/bridal-edit", {"remove_hero": True}, format="json")
    assert gone.data["hero_url"] is None

    assert (
        c.delete("/api/v1/admin/collections/bridal-edit").status_code == 403
    )  # catalogue role cannot delete
    assert owner.delete("/api/v1/admin/collections/bridal-edit").status_code == 204
    assert c.get("/api/v1/admin/collections").data == []
    assert (
        c.post("/api/v1/admin/collections", {"title": "Bridal Edit"}, format="json").status_code
        == 201
    )
