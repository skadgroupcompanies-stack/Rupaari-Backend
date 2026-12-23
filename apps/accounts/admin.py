"""Accounts admin registration with Unfold styling."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from unfold.admin import ModelAdmin
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from apps.accounts.models import User, UserSession


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm

    list_display = [
        "email",
        "phone",
        "full_name",
        "is_staff",
        "is_active",
        "email_verified",
        "phone_verified",
        "created_at",
    ]
    list_filter = [
        "is_staff",
        "is_superuser",
        "is_active",
        "email_verified",
        "phone_verified",
        "marketing_consent",
    ]
    search_fields = ["phone", "email", "full_name"]
    ordering = ["-created_at"]

    fieldsets = (
        (None, {"fields": ("phone", "email", "password")}),
        ("Personal info", {"fields": ("full_name", "google_id")}),
        (
            "Verification & Consent",
            {"fields": ("email_verified", "phone_verified", "marketing_consent", "consent_at")},
        ),
        (
            "Permissions",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        ("Important dates", {"fields": ("last_login",)}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("phone", "full_name", "email", "password"),
            },
        ),
    )


@admin.register(UserSession)
class UserSessionAdmin(ModelAdmin):
    list_display = ["user", "ip_address", "last_activity", "is_active", "created_at"]
    list_filter = ["is_active", "created_at"]
    search_fields = ["user__phone", "user__email", "ip_address", "refresh_token_jti"]
    readonly_fields = [f.name for f in UserSession._meta.fields]

    def has_add_permission(self, request):
        return False
