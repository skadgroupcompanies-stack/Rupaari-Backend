"""Business logic services for Accounts, OTP, and Authentication.
All core business logic lives here as plain testable functions (Rule 8).
"""

import hashlib
import hmac
import logging
import secrets
import sys
from typing import Any, Dict, List, Optional

import phonenumbers
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from rest_framework.exceptions import AuthenticationFailed, Throttled, ValidationError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User, UserSession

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


def _otp_hash(phone: str, otp: str) -> str:
    """Produces SHA-256 hash using the server-side OTP pepper."""
    salt = getattr(settings, "OTP_PEPPER", "rupaari_pepper_2026")
    return hashlib.sha256(f"{phone}:{otp}:{salt}".encode()).hexdigest()


def request_otp(phone_input: str, client_ip: str) -> Dict[str, Any]:
    """Generates and securely stores a 6-digit OTP in Redis with strict rate limiting."""
    phone = normalize_phone(phone_input)

    # 1. Check if phone is locked out
    lockout_key = f"otp_lockout:{phone}"
    if cache.get(lockout_key):
        raise Throttled(
            detail="Too many failed attempts. Account temporarily locked for 30 minutes."
        )

    # 2. Check rate limit per phone (max 3 per 10 minutes)
    phone_rate_key = f"otp_rate_phone:{phone}"
    phone_requests = cache.get(phone_rate_key, 0)
    if phone_requests >= MAX_OTP_REQUESTS_PER_10_MIN:
        raise Throttled(detail="Maximum OTP requests reached. Please try again after 10 minutes.")

    # 3. Check rate limit per IP
    ip_rate_key = f"otp_rate_ip:{client_ip}"
    ip_requests = cache.get(ip_rate_key, 0)
    if ip_requests >= MAX_IP_REQUESTS_PER_10_MIN:
        logger.warning("Suspicious OTP request velocity from IP: %s", client_ip)
        raise Throttled(detail="Too many requests from this network. Please verify with CAPTCHA.")

    # Increment counters
    cache.set(phone_rate_key, phone_requests + 1, timeout=600)
    cache.set(ip_rate_key, ip_requests + 1, timeout=600)

    # 4. Generate 6-digit OTP
    otp_code = f"{secrets.randbelow(900000) + 100000}"
    hashed_otp = _otp_hash(phone, otp_code)

    # Store hashed OTP and attempt counter in Redis
    otp_storage_key = f"otp_code:{phone}"
    cache.set(otp_storage_key, {"hash": hashed_otp, "attempts": 0}, timeout=OTP_EXPIRY_SECONDS)

    # 5. Dispatch SMS / WhatsApp Celery task
    from apps.notifications.services import send_otp_notification

    send_otp_notification(phone=phone, otp=otp_code)

    response_data: Dict[str, Any] = {
        "status": "sent",
        "phone": phone,
        "expires_in": OTP_EXPIRY_SECONDS,
    }
    # In development or testing mode, provide OTP in debug payload for testing convenience
    import sys

    if (
        settings.DEBUG
        or getattr(settings, "TESTING", False)
        or "pytest" in sys.modules
        or "test" in sys.argv
    ):
        response_data["debug_otp"] = otp_code

    return response_data


def _consume_otp(phone: str, otp_input: str) -> None:
    """Checks a 6-digit OTP for an already-normalised phone and deletes it once it is valid.

    Raises ValidationError / Throttled on a wrong, expired or over-tried code.
    """
    otp_storage_key = f"otp_code:{phone}"
    lockout_key = f"otp_lockout:{phone}"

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
    input_hash = _otp_hash(phone, otp_input.strip())

    if not hmac.compare_digest(input_hash, expected_hash):
        record["attempts"] = attempts
        cache.set(otp_storage_key, record, timeout=OTP_EXPIRY_SECONDS)
        remaining = MAX_OTP_ATTEMPTS - attempts
        raise ValidationError({"otp": f"Invalid OTP code. {remaining} attempt(s) remaining."})

    # OTP is valid -> clear key
    cache.delete(otp_storage_key)


@transaction.atomic
def verify_otp(
    phone_input: str,
    otp_input: str,
    client_ip: str,
    user_agent: str = "",
    guest_token: Optional[str] = None,
) -> Dict[str, Any]:
    """Verifies the OTP, updates attempt counts, logs in or registers user, and merges guest state."""
    phone = normalize_phone(phone_input)
    _consume_otp(phone, otp_input)

    # Find or create user
    user, created = User.objects.get_or_create(
        phone=phone,
        defaults={"phone_verified": True, "is_active": True},
    )
    if not user.phone_verified:
        user.phone_verified = True
        user.save(update_fields=["phone_verified"])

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
    phone_input: str,
    otp_input: str,
    password: str,
    full_name: str,
    email: Optional[str],
    client_ip: str,
    user_agent: str = "",
    guest_token: Optional[str] = None,
) -> Dict[str, Any]:
    """Creates (or finishes) a customer account: OTP proves the phone, then name and password are set.

    A phone that already has a password is refused, so this cannot be used to take over an account.
    """
    phone = normalize_phone(phone_input)
    existing = User.objects.filter(phone=phone).first()
    if existing and existing.has_usable_password():
        raise ValidationError(
            {"phone": "An account with this mobile number already exists. Please sign in."}
        )
    email = (email or "").strip().lower() or None
    if (
        email
        and User.objects.filter(email=email).exclude(pk=existing.pk if existing else None).exists()
    ):
        raise ValidationError({"email": "An account with this email already exists."})

    result = verify_otp(
        phone_input=phone,
        otp_input=otp_input,
        client_ip=client_ip,
        user_agent=user_agent,
        guest_token=guest_token,
    )
    user = result["user"]
    user.full_name = full_name.strip()
    if email:
        user.email = email
    user.set_password(password)
    user.save(update_fields=["full_name", "email", "password"])
    return result


@transaction.atomic
def reset_password_with_otp(phone_input: str, otp_input: str, new_password: str) -> None:
    """Sets a new password after the OTP sent to the phone is verified. Does not sign anyone in."""
    phone = normalize_phone(phone_input)
    _consume_otp(phone, otp_input)
    user = User.objects.filter(phone=phone, is_active=True).first()
    if not user:
        raise ValidationError({"phone": "No account found for this mobile number."})
    user.set_password(new_password)
    user.save(update_fields=["password"])


def authenticate_password(
    phone_input: str,
    password: str,
    client_ip: str,
    user_agent: str = "",
    guest_token: Optional[str] = None,
    email: Optional[str] = None,
) -> Dict[str, Any]:
    """Authenticates a customer with phone + password. Staff may sign in with their email instead."""
    if phone_input:
        user = User.objects.filter(phone=normalize_phone(phone_input)).first()
    else:
        user = User.objects.filter(email__iexact=(email or "").strip(), is_staff=True).first()
    if not user or not user.check_password(password):
        raise AuthenticationFailed("Invalid phone number or password.")
    if not user.is_active:
        raise AuthenticationFailed("Account has been disabled.")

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
        user = User.objects.filter(email=email).first()

    if not user:
        # Create a provisional user (they can link phone later)
        dummy_phone = f"+9199999{secrets.randbelow(90000) + 10000}"
        user = User.objects.create(
            phone=dummy_phone,
            email=email,
            full_name=name,
            google_id=google_id,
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

        Order.objects.filter(user__isnull=True, guest_phone=user.phone).update(user=user)
        if user.email:
            Order.objects.filter(user__isnull=True, guest_email=user.email).update(user=user)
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
