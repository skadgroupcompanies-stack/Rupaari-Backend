"""Serializers for accounts and authentication endpoints."""

from rest_framework import serializers

from apps.accounts.models import User, UserSession


class OTPRequestSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20, required=True)


class OTPVerifySerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20, required=True)
    otp = serializers.CharField(max_length=6, min_length=6, required=True)


class PasswordLoginSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20, required=True)
    password = serializers.CharField(write_only=True, required=True)


class RegisterSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20, required=True)
    otp = serializers.CharField(max_length=6, min_length=6, required=True)
    full_name = serializers.CharField(max_length=255, min_length=2, required=True)
    password = serializers.CharField(write_only=True, min_length=8, max_length=128, required=True)
    email = serializers.EmailField(required=False, allow_blank=True)


class PasswordResetSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20, required=True)
    otp = serializers.CharField(max_length=6, min_length=6, required=True)
    new_password = serializers.CharField(
        write_only=True, min_length=8, max_length=128, required=True
    )


class GoogleAuthSerializer(serializers.Serializer):
    id_token = serializers.CharField(required=True)


class UserProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "phone",
            "phone_verified",
            "email",
            "full_name",
            "marketing_consent",
            "consent_at",
            "is_staff",
            "created_at",
        ]
        read_only_fields = ["id", "phone", "phone_verified", "is_staff", "created_at"]


class UserSessionSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserSession
        fields = ["id", "ip_address", "user_agent", "last_activity", "is_active", "created_at"]
        read_only_fields = fields
