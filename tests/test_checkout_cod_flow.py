"""Customer places a cash-on-delivery order and sees it in My orders (what the storefront does)."""

import uuid

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Product, Variant
from apps.inventory.models import Inventory


@pytest.mark.django_db
def test_cod_order_end_to_end():
    product = Product.objects.create(
        title="Flow Saree", slug="flow-saree", status="live", short_line="x", description="x",
        story="x", primary_color="Red", weight_g=700,
    )  # fmt: skip
    variant = Variant.objects.create(
        product=product, sku="FLOW-1", color_name="Red", mrp_paise=1200000, price_paise=1000000
    )
    Inventory.objects.create(variant=variant, on_hand=2)
    user = User.objects.create_user(
        phone="+919840111122", password="Cust-pass-1", full_name="Meera"
    )
    c = APIClient()
    c.force_authenticate(user)

    assert (
        c.post(
            "/api/v1/bag/items", {"variant_id": str(variant.id), "qty": 1}, format="json"
        ).status_code
        == 201
    )
    addr = {
        "name": "Meera Rao", "phone": "+919840111122", "line1": "12 Temple Road", "line2": "Mylapore",
        "city": "Chennai", "state": "Tamil Nadu", "pincode": "600004", "is_cod": True,
    }  # fmt: skip
    start = c.post(
        "/api/v1/checkout/start", {"shipping_address": addr}, format="json",
        HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()),
    )  # fmt: skip
    assert start.status_code == 201, start.data
    cod = c.post(
        "/api/v1/checkout/cod/otp",
        {"order_id": start.data["order_id"], "otp": "123456"},
        format="json",
    )
    assert cod.status_code == 200, cod.data

    listing = c.get("/api/v1/orders/?expand=1")
    assert listing.status_code == status.HTTP_200_OK
    order = listing.data[0]
    assert order["status"] == "confirmed" and order["payment_status"] == "cod_pending"
    item = order["items"][0]
    assert (item["product_slug"], item["color_name"], item["qty"]) == ("flow-saree", "Red", 1)
    assert order["shipping_address"]["pincode"] == "600004"
    assert Inventory.objects.get(variant=variant).available_qty == 1

    plain = c.get("/api/v1/orders/")
    assert "items" not in plain.data[0]
