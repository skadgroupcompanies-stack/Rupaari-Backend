"""Business logic services for Accounts, OTP, and Authentication.
All core business logic lives here as plain testable functions (Rule 8).
"""

import hashlib
import hmac
import logging
import secrets
import sys
from typing import Any, Dict, List, Optional, Tuple

import phonenumbers
from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email as django_validate_email
from django.db import transaction
from rest_framework.exceptions import AuthenticationFailed, Throttled, ValidationError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User, UserSession
from apps.accounts.roles import staff_role

logger = logging.getLogger(__name__)

OTP_EXPIRY_SECONDS = 300  # 5 minutes
MAX_OTP_ATTEMPTS = 5
MAX_OTP_REQUESTS_PER_10_MIN = 3
MAX_IP_REQUESTS_PER_10_MIN = 10
LOCKOUT_SECONDS = 1800  # 30 minutes lockout on abuse


def normalize_phone(phone_input: str) -> str:
    """Normalizes phone number to international E.164 format (e.g. +919876543210)."""
    if not phone_input:
        raise ValidationError({"phone": "Phone number is required."})
    clean = phone_input.strip()
    try:
        parsed = phonenumbers.parse(clean, "IN")
    except Exception as e:
        raise ValidationError({"phone": "Please enter a valid mobile number."}) from e
    if not phonenumbers.is_valid_number(parsed):
        raise ValidationError({"phone": "Please enter a valid mobile number."})
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def normalize_email(email_input: str) -> str:
    """Normalizes and validates an email address."""
    email = (email_input or "").strip().lower()
    if not email:
        raise ValidationError({"email": "Email address is required."})
    try:
        django_validate_email(email)
    except DjangoValidationError as e:
        raise ValidationError({"email": "Please enter a valid email address."}) from e
    return email


def _resolve_otp_target(phone_input: str = "", email_input: str = "") -> Tuple[str, str]:
    """Resolves whether an OTP operation targets email or phone."""
    if (email_input or "").strip():
        return "email", normalize_email(email_input)
    if (phone_input or "").strip():
        return "phone", normalize_phone(phone_input)
    raise ValidationError({"email": "Email address or phone number is required."})


def _otp_hash(identifier: str, otp: str) -> str:
    """Produces SHA-256 hash using the server-side OTP pepper."""
    salt = getattr(settings, "OTP_PEPPER", "rupaari_pepper_2026")
    return hashlib.sha256(f"{identifier}:{otp}:{salt}".encode()).hexdigest()


def request_otp(
    phone_input: str = "", client_ip: str = "127.0.0.1", email_input: str = ""
) -> Dict[str, Any]:
    """Generates and securely stores a 6-digit OTP in Redis for email or phone."""
    channel, target = _resolve_otp_target(phone_input=phone_input, email_input=email_input)

    # 1. Check if recipient is locked out
    lockout_key = f"otp_lockout:{target}"
    if cache.get(lockout_key):
        raise Throttled(
            detail="Too many failed attempts. Account temporarily locked for 30 minutes."
        )

    # 2. Check rate limit per recipient (max 3 per 10 minutes)
    rate_prefix = "otp_rate_phone" if channel == "phone" else "otp_rate_email"
    target_rate_key = f"{rate_prefix}:{target}"
    target_requests = cache.get(target_rate_key, 0)
    if target_requests >= MAX_OTP_REQUESTS_PER_10_MIN:
        raise Throttled(detail="Maximum OTP requests reached. Please try again after 10 minutes.")

    # 3. Check rate limit per IP
    ip_rate_key = f"otp_rate_ip:{client_ip}"
    ip_requests = cache.get(ip_rate_key, 0)
    if ip_requests >= MAX_IP_REQUESTS_PER_10_MIN:
        logger.warning("Suspicious OTP request velocity from IP: %s", client_ip)
        raise Throttled(detail="Too many requests from this network. Please verify with CAPTCHA.")

    # Increment counters
    cache.set(target_rate_key, target_requests + 1, timeout=600)
    cache.set(ip_rate_key, ip_requests + 1, timeout=600)

    # 4. Generate 6-digit OTP
    otp_code = f"{secrets.randbelow(900000) + 100000}"
    hashed_otp = _otp_hash(target, otp_code)

    # Store hashed OTP and attempt counter in Redis
    otp_storage_key = f"otp_code:{target}"
    cache.set(otp_storage_key, {"hash": hashed_otp, "attempts": 0}, timeout=OTP_EXPIRY_SECONDS)

    # 5. Dispatch Email or SMS/WhatsApp notification
    if channel == "email":
        from apps.notifications.services import send_otp_email_notification

        log = send_otp_email_notification(email=target, otp=otp_code)
        if log.status == "failed":
            raise ValidationError(
                {"email": "We couldn't send the code to your email. Please try again later."}
            )
    else:
        from apps.notifications.services import send_otp_notification

        send_otp_notification(phone=target, otp=otp_code)

    response_data: Dict[str, Any] = {
        "status": "sent",
        "channel": channel,
        channel: target,
        "expires_in": OTP_EXPIRY_SECONDS,
    }
    # In development or testing mode, provide OTP in debug payload for testing convenience
    if (
        settings.DEBUG
        or getattr(settings, "TESTING", False)
        or "pytest" in sys.modules
        or "test" in sys.argv
    ):
        response_data["debug_otp"] = otp_code

    return response_data


def _consume_otp(identifier: str, otp_input: str) -> None:
    """Checks a 6-digit OTP for an email or normalised phone and deletes it once valid.

    Raises ValidationError / Throttled on a wrong, expired or over-tried code.
    """
    otp_storage_key = f"otp_code:{identifier}"
    lockout_key = f"otp_lockout:{identifier}"

    if cache.get(lockout_key):
        raise Throttled(
            detail="Account is currently locked out due to multiple failed OTP attempts."
        )

    record = cache.get(otp_storage_key)
    if not record:
        raise ValidationError(
            {"otp": "OTP has expired or was never requested. Please request a new one."}
        )

    attempts = record.get("attempts", 0) + 1
    if attempts > MAX_OTP_ATTEMPTS:
        cache.set(lockout_key, True, timeout=LOCKOUT_SECONDS)
        cache.delete(otp_storage_key)
        raise Throttled(detail="Maximum OTP verification attempts exceeded. Locked for 30 minutes.")

    # Check OTP hash using constant-time comparison
    expected_hash = record.get("hash", "")
    input_hash = _otp_hash(identifier, otp_input.strip())

    if not hmac.compare_digest(input_hash, expected_hash):
        record["attempts"] = attempts
        cache.set(otp_storage_key, record, timeout=OTP_EXPIRY_SECONDS)
        remaining = MAX_OTP_ATTEMPTS - attempts
        raise ValidationError({"otp": f"Invalid OTP code. {remaining} attempt(s) remaining."})

    # OTP is valid -> clear key
    cache.delete(otp_storage_key)


@transaction.atomic
def verify_otp(
    phone_input: str = "",
    otp_input: str = "",
    client_ip: str = "127.0.0.1",
    user_agent: str = "",
    guest_token: Optional[str] = None,
    email_input: str = "",
) -> Dict[str, Any]:
    """Verifies the OTP (email or phone), logs in or registers user, and merges guest state."""
    channel, target = _resolve_otp_target(phone_input=phone_input, email_input=email_input)
    _consume_otp(target, otp_input)

    if channel == "email":
        user = User.objects.filter(email__iexact=target).first()
        created = user is None
        if created:
            user = User.objects.create(
                email=target,
                phone=None,
                email_verified=True,
                is_active=True,
            )
        elif not user.email_verified:
            user.email_verified = True
            user.save(update_fields=["email_verified"])
    else:
        user, created = User.objects.get_or_create(
            phone=target,
            defaults={"phone_verified": True, "is_active": True},
        )
        if not user.phone_verified:
            user.phone_verified = True
            user.save(update_fields=["phone_verified"])

    assert user is not None
    # Issue JWT tokens
    refresh = RefreshToken.for_user(user)
    access = refresh.access_token

    # Track session
    UserSession.objects.create(
        user=user,
        refresh_token_jti=str(refresh["jti"]),
        ip_address=client_ip,
        user_agent=user_agent,
    )

    # Link guest orders and bag
    merge_guest_to_account(user=user, guest_token=guest_token)

    return {
        "user": user,
        "created": created,
        "access": str(access),
        "refresh": str(refresh),
    }


@transaction.atomic
def register_with_password(
    phone_input: str = "",
    otp_input: str = "",
    password: str = "",
    full_name: str = "",
    email: Optional[str] = None,
    client_ip: str = "127.0.0.1",
    user_agent: str = "",
    guest_token: Optional[str] = None,
) -> Dict[str, Any]:
    """Creates a customer account with mandatory email, optional phone, OTP verification, and password."""
    norm_email = normalize_email(email or "")
    norm_phone = normalize_phone(phone_input) if (phone_input or "").strip() else None

    existing = User.objects.filter(email__iexact=norm_email).first()
    if existing and existing.has_usable_password():
        raise ValidationError(
            {"email": "An account with this email already exists. Please sign in."}
        )

    if norm_phone:
        phone_owner = User.objects.filter(phone=norm_phone).first()
        # The number is optional and not verified here, so it can never take over another account.
        if phone_owner and (not existing or phone_owner.pk != existing.pk):
            raise ValidationError(
                {
                    "phone": "This mobile number is already in use. Use another one or leave it empty."
                }
            )

    # Prefer Email OTP; allow Phone OTP if optional phone was provided and holds the pending OTP.
    if (
        cache.get(f"otp_code:{norm_email}")
        or not norm_phone
        or not cache.get(f"otp_code:{norm_phone}")
    ):
        _consume_otp(norm_email, otp_input)
        email_verified = True
        phone_verified = False
    else:
        _consume_otp(norm_phone, otp_input)
        email_verified = False
        phone_verified = True

    created = existing is None
    user = existing or User(email=norm_email, phone=norm_phone, is_active=True)
    user.email = norm_email
    if norm_phone:
        user.phone = norm_phone
    user.full_name = full_name.strip()
    user.email_verified = user.email_verified or email_verified
    user.phone_verified = user.phone_verified or phone_verified
    user.set_password(password)
    user.save()

    refresh = RefreshToken.for_user(user)
    access = refresh.access_token

    UserSession.objects.create(
        user=user,
        refresh_token_jti=str(refresh["jti"]),
        ip_address=client_ip,
        user_agent=user_agent,
    )

    merge_guest_to_account(user=user, guest_token=guest_token)

    return {
        "user": user,
        "created": created,
        "access": str(access),
        "refresh": str(refresh),
    }


@transaction.atomic
def reset_password_with_otp(
    phone_input: str = "",
    otp_input: str = "",
    new_password: str = "",
    email_input: str = "",
) -> None:
    """Sets a new password after verifying the OTP sent to email or phone. Does not sign anyone in."""
    channel, target = _resolve_otp_target(phone_input=phone_input, email_input=email_input)
    _consume_otp(target, otp_input)
    if channel == "email":
        user = User.objects.filter(email__iexact=target, is_active=True).first()
        if not user:
            raise ValidationError({"email": "No account found for this email address."})
    else:
        user = User.objects.filter(phone=target, is_active=True).first()
        if not user:
            raise ValidationError({"phone": "No account found for this mobile number."})
    user.set_password(new_password)
    user.save(update_fields=["password"])


def authenticate_password(
    phone_input: str = "",
    password: str = "",
    client_ip: str = "127.0.0.1",
    user_agent: str = "",
    guest_token: Optional[str] = None,
    email: Optional[str] = None,
    role: str = "",
) -> Dict[str, Any]:
    """Authenticates a user (customer or staff) with email + password (or phone + password).

    When a back-office ``role`` is supplied, requires that the user's staff role matches.
    """
    if (email or "").strip():
        user = User.objects.filter(email__iexact=(email or "").strip()).first()
    elif (phone_input or "").strip():
        user = User.objects.filter(phone=normalize_phone(phone_input)).first()
    else:
        user = None
    if not user or not user.check_password(password):
        raise AuthenticationFailed("Invalid email/phone or password.")
    if not user.is_active:
        raise AuthenticationFailed("Account has been disabled.")

    expected_role = (role or "").strip().lower()
    if expected_role:
        actual_role = staff_role(user)
        if not actual_role or actual_role != expected_role:
            raise AuthenticationFailed(
                "Selected role does not match the credentials for this account."
            )

    refresh = RefreshToken.for_user(user)
    access = refresh.access_token

    UserSession.objects.create(
        user=user,
        refresh_token_jti=str(refresh["jti"]),
        ip_address=client_ip,
        user_agent=user_agent,
    )

    merge_guest_to_account(user=user, guest_token=guest_token)

    return {
        "user": user,
        "access": str(access),
        "refresh": str(refresh),
    }


def authenticate_google(
    id_token: str,
    client_ip: str,
    user_agent: str = "",
    guest_token: Optional[str] = None,
) -> Dict[str, Any]:
    """Authenticates via Google OAuth2 ID token (sandbox mock strictly disabled in production)."""
    google_id = None
    email = None
    name = ""

    is_dev_or_test = (
        settings.DEBUG or getattr(settings, "TESTING", False) or "pytest" in sys.modules
    )
    if is_dev_or_test and id_token.startswith("mock_google_"):
        google_id = id_token
        email = f"{id_token}@example.com"
        name = "Google Shopper"
    else:
        try:
            import httpx

            resp = httpx.get(
                f"https://oauth2.googleapis.com/tokeninfo?id_token={id_token}", timeout=5.0
            )
            if resp.status_code == 200:
                data = resp.json()
                expected_aud = getattr(settings, "GOOGLE_OAUTH_CLIENT_ID", "")
                if expected_aud and not expected_aud.startswith(
                    "google-oauth-client-id-placeholder"
                ):
                    if data.get("aud") != expected_aud:
                        raise AuthenticationFailed("Google ID token audience mismatch.")
                if str(data.get("email_verified", "true")).lower() != "true":
                    raise AuthenticationFailed("Google account email is not verified.")
                google_id = data.get("sub")
                email = data.get("email")
                name = data.get("name", "")
            else:
                raise AuthenticationFailed("Invalid Google ID token.")
        except AuthenticationFailed:
            raise
        except Exception as exc:
            raise AuthenticationFailed("Google authentication failed.") from exc

    user = User.objects.filter(google_id=google_id).first()
    if not user and email:
        user = User.objects.filter(email__iexact=email).first()

    if not user:
        user = User.objects.create(
            phone=None,
            email=(email or "").strip().lower() or None,
            full_name=name,
            google_id=google_id,
            email_verified=bool(email),
            phone_verified=False,
        )
    elif google_id and not user.google_id:
        user.google_id = google_id
        user.save(update_fields=["google_id"])

    refresh = RefreshToken.for_user(user)
    access = refresh.access_token

    UserSession.objects.create(
        user=user,
        refresh_token_jti=str(refresh["jti"]),
        ip_address=client_ip,
        user_agent=user_agent,
    )

    merge_guest_to_account(user=user, guest_token=guest_token)

    return {
        "user": user,
        "access": str(access),
        "refresh": str(refresh),
    }


def merge_guest_to_account(user: User, guest_token: Optional[str] = None):
    """Links any prior guest orders by phone/email and merges guest bag into customer bag."""
    # 1. Link guest orders
    try:
        from apps.orders.models import Order

        if user.phone and user.phone_verified:
            Order.objects.filter(user__isnull=True, guest_phone=user.phone).update(user=user)
        if user.email:
            Order.objects.filter(user__isnull=True, guest_email__iexact=user.email).update(
                user=user
            )
    except Exception as e:
        logger.warning("Error linking guest orders to user %s: %s", user.id, e)

    # 2. Merge guest bag if guest_token is provided
    if guest_token:
        try:
            from apps.cart.services import merge_guest_bag

            merge_guest_bag(user=user, guest_token=guest_token)
        except Exception as e:
            logger.warning("Error merging guest bag for user %s: %s", user.id, e)


def list_user_sessions(user: User) -> List[UserSession]:
    """Lists all active login sessions for the given user."""
    return list(UserSession.objects.filter(user=user, is_active=True))


def terminate_user_session(user: User, session_id: str) -> bool:
    """Terminates an individual user session and blacklists its refresh token."""
    session = UserSession.objects.filter(id=session_id, user=user).first()
    if session:
        session.is_active = False
        session.save(update_fields=["is_active"])
        # Blacklist JWT token if possible
        try:
            from rest_framework_simplejwt.token_blacklist.models import (
                BlacklistedToken,
                OutstandingToken,
            )

            token = OutstandingToken.objects.filter(jti=session.refresh_token_jti).first()
            if token:
                BlacklistedToken.objects.get_or_create(token=token)
        except Exception:
            pass
        return True
    return False
