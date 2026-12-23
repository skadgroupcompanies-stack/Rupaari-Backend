"""Serializers for accounts and authentication endpoints."""

from rest_framework import serializers

from apps.accounts.models import User, UserSession
from apps.accounts.roles import ROLE_ORDER, staff_role


def _validate_phone_or_email(attrs: dict) -> dict:
    """Ensure at least one login/OTP identifier (email or phone) is provided."""
    phone = (attrs.get("phone") or "").strip()
    email = (attrs.get("email") or "").strip().lower()
    if not (phone or email):
        raise serializers.ValidationError("Enter your email address or mobile number.")
    if phone:
        attrs["phone"] = phone
    if email:
        attrs["email"] = email
    return attrs


class _IdentifierMixin(serializers.Serializer):
    """Shared optional email/phone fields for OTP and password login serializers."""

    email = serializers.EmailField(required=False, allow_blank=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)

    def validate(self, attrs):
        return _validate_phone_or_email(attrs)


class OTPRequestSerializer(_IdentifierMixin):
    pass


class OTPVerifySerializer(_IdentifierMixin):
    otp = serializers.CharField(max_length=6, min_length=6, required=True)


class PasswordLoginSerializer(_IdentifierMixin):
    # Customers and staff sign in with email + password (phone also accepted as fallback).
    password = serializers.CharField(write_only=True, required=True)
    role = serializers.ChoiceField(
        choices=[(r, r) for r in ROLE_ORDER],
        required=False,
        allow_blank=True,
        default="",
    )

    def validate(self, attrs):
        attrs = super().validate(attrs)
        role = (attrs.get("role") or "").strip().lower()
        attrs["role"] = role
        if role and not (attrs.get("email") or "").strip():
            raise serializers.ValidationError(
                {"email": "Staff login with role requires an email address."}
            )
        return attrs


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField(required=True)
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    otp = serializers.CharField(max_length=6, min_length=6, required=True)
    full_name = serializers.CharField(max_length=255, min_length=2, required=True)
    password = serializers.CharField(write_only=True, min_length=8, max_length=128, required=True)


class PasswordResetSerializer(_IdentifierMixin):
    otp = serializers.CharField(max_length=6, min_length=6, required=True)
    new_password = serializers.CharField(
        write_only=True, min_length=8, max_length=128, required=True
    )


class GoogleAuthSerializer(serializers.Serializer):
    id_token = serializers.CharField(required=True)


class UserProfileSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()

    def get_role(self, obj):
        """Back-office role (owner, manager, catalogue, ...) for staff, null for customers."""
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
            "is_staff",
            "role",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "phone",
            "phone_verified",
            "email_verified",
            "is_staff",
            "role",
            "created_at",
        ]


class UserSessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserSession
        fields = ["id", "ip_address", "user_agent", "last_activity", "is_active", "created_at"]
        read_only_fields = fields
