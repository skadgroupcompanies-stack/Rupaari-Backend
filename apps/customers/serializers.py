"""Serializers for customer profile, addresses, and wishlist."""

from rest_framework import serializers

from apps.accounts.models import User
from apps.accounts.roles import staff_role
from apps.customers.models import Address, DeletionRequest, Wishlist


class CustomerProfileSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    def get_role(self, obj):
        """Back-office role (owner, manager, ...) for staff accounts, null for customers."""
        return staff_role(obj)

    class Meta:
        model = User
        fields = [
            "id",
            "phone",
            "phone_verified",
            "email",
            "email_verified",
            "full_name",
            "marketing_consent",
            "consent_at",
            "role",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "phone",
            "phone_verified",
            "email_verified",
            "role",
            "created_at",
        ]


class AddressSerializer(serializers.ModelSerializer):
    class Meta:
        model = Address
        fields = [
            "id",
            "name",
            "phone",
            "line1",
            "line2",
            "landmark",
            "city",
            "state",
            "pincode",
            "country",
            "is_default",
            "type",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate_pincode(self, value: str):
        val = value.strip().replace(" ", "")
        if not val.isdigit() or len(val) != 6:
            raise serializers.ValidationError("Please provide a valid 6-digit Indian PIN code.")
        return val


class WishlistSerializer(serializers.ModelSerializer):
    product_title = serializers.CharField(source="product.title", read_only=True)
    product_slug = serializers.CharField(source="product.slug", read_only=True)
    primary_image = serializers.SerializerMethodField()
    price_paise = serializers.SerializerMethodField()

    class Meta:
        model = Wishlist
        fields = [
            "id",
            "product",
            "product_title",
            "product_slug",
            "primary_image",
            "price_paise",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def get_primary_image(self, obj):
        primary = obj.product.media.filter(is_primary=True).first() or obj.product.media.first()
        return primary.file.url if primary and primary.file else None

    def get_price_paise(self, obj):
        variant = obj.product.variants.first()
        return variant.price_paise if variant else 0


class DeletionRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeletionRequest
        fields = ["id", "reason", "status", "created_at"]
        read_only_fields = ["id", "status", "created_at"]
