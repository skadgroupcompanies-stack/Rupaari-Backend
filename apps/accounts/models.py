"""Accounts models for RUPAARI."""

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models

from apps.core.models import BaseModel


class UserManager(BaseUserManager):
    """Custom manager supporting email-first and phone-based authentication."""

    def create_user(self, phone: str = None, password: str = None, **extra_fields):
        email = extra_fields.get("email")
        if not phone and not email:
            raise ValueError("Either email address or phone number is required.")

        if phone:
            phone = phone.strip().replace(" ", "").replace("-", "")
            if not phone.startswith("+"):
                if len(phone) == 10:
                    phone = f"+91{phone}"
                else:
                    phone = f"+{phone}"
        else:
            phone = None

        if email:
            extra_fields["email"] = self.normalize_email(email).strip().lower()

        user = self.model(phone=phone, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, phone: str = None, password: str = None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        if phone:
            extra_fields.setdefault("phone_verified", True)
        if extra_fields.get("email"):
            extra_fields.setdefault("email_verified", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(phone=phone, password=password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, BaseModel):
    """Custom User model supporting email-primary and phone authentication."""

    phone = models.CharField(
        max_length=20,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
        help_text="Optional E.164 phone number, e.g., +919876543210",
    )
    phone_verified = models.BooleanField(default=False)
    email = models.EmailField(unique=True, null=True, blank=True, db_index=True)
    email_verified = models.BooleanField(default=False)
    full_name = models.CharField(max_length=255, blank=True)
    password = models.CharField(max_length=128, null=True, blank=True)
    google_id = models.CharField(max_length=255, unique=True, null=True, blank=True)

    is_staff = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    marketing_consent = models.BooleanField(default=False)
    consent_at = models.DateTimeField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = "User"
        verbose_name_plural = "Users"
        indexes = [
            models.Index(fields=["phone"]),
            models.Index(fields=["email"]),
        ]

    def __str__(self):
        name = self.full_name or self.email or "Customer"
        identifier = self.email or self.phone or str(self.id)
        return f"{name} ({identifier})"

    @property
    def display_name(self) -> str:
        return self.full_name or self.email or self.phone or "Customer"


class UserSession(BaseModel):
    """Tracks active user sessions and refresh tokens for remote termination."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sessions")
    refresh_token_jti = models.CharField(max_length=255, unique=True, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    last_activity = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-last_activity"]
        verbose_name = "User Session"
        verbose_name_plural = "User Sessions"

    def __str__(self):
        return f"{self.user.display_name} - {self.ip_address} ({self.created_at:%Y-%m-%d})"
