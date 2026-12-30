"""Serializers for customer profile, addresses, and wishlist."""

import re

from django.utils import timezone
from rest_framework import serializers

from apps.accounts.models import User
from apps.accounts.roles import staff_role
from apps.customers.models import Address, DeletionRequest, Wishlist


class CustomerProfileSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    def get_role(self, obj):
        """Back-office role (owner, manager, ...) for staff accounts, null for customers."""
        return staff_role(obj)

    def validate_phone(self, value):
        if value in (None, ""):
            return None
        cleaned = re.sub(r"[\s\-()]", "", str(value).strip())
        if not cleaned:
            return None
        if not cleaned.startswith("+"):
            cleaned = f"+91{cleaned}" if len(cleaned) == 10 else f"+{cleaned}"
        if not re.match(r"^\+\d{8,15}$", cleaned):
            raise serializers.ValidationError("Enter a valid mobile number.")
        qs = User.objects.filter(phone=cleaned)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError(
                "This mobile number is already used on another account."
            )
        return cleaned

    def update(self, instance, validated_data):
        if "phone" in validated_data and validated_data["phone"] != instance.phone:
            instance.phone_verified = False
        if (
            "marketing_consent" in validated_data
            and validated_data["marketing_consent"] != instance.marketing_consent
        ):
            instance.consent_at = timezone.now()
        return super().update(instance, validated_data)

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
            "phone_verified",
            "email",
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

    def validate_phone(self, value: str):
        val = (value or "").strip()
        if len(re.sub(r"\D", "", val)) < 8:
            raise serializers.ValidationError("Please provide a valid phone number for delivery.")
        return val

    def validate(self, attrs):
        country = (
            attrs.get("country") or (self.instance.country if self.instance else "India") or "India"
        ).strip()
        pincode = attrs.get("pincode")
        if pincode is not None:
            val = pincode.strip()
            if country.lower() == "india":
                compact = val.replace(" ", "")
                if not compact.isdigit() or len(compact) != 6:
                    raise serializers.ValidationError(
                        {"pincode": "Please provide a valid 6-digit Indian PIN code."}
                    )
                attrs["pincode"] = compact
            else:
                if not re.match(r"^[A-Za-z0-9][A-Za-z0-9 -]{1,8}[A-Za-z0-9]$", val):
                    raise serializers.ValidationError(
                        {"pincode": "Please provide a valid postal or ZIP code."}
                    )
                attrs["pincode"] = val
        return attrs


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
