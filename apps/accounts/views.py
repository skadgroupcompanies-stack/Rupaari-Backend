"""Views for Accounts and Authentication."""

from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.serializers import (
    GoogleAuthSerializer,
    OTPRequestSerializer,
    OTPVerifySerializer,
    PasswordLoginSerializer,
    PasswordResetSerializer,
    RegisterSerializer,
    UserProfileSerializer,
    UserSessionSerializer,
)
from apps.accounts.services import (
    authenticate_google,
    authenticate_password,
    list_user_sessions,
    register_with_password,
    request_otp,
    reset_password_with_otp,
    terminate_user_session,
    verify_otp,
)


def _get_client_ip(request) -> str:
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "127.0.0.1")


def _set_jwt_cookies(response: Response, access_token: str, refresh_token: str) -> Response:
    """Attaches JWT tokens into secure, httpOnly cookies according to RUPAARI security standards."""
    cookie_kwargs = {
        "httponly": settings.SIMPLE_JWT.get("AUTH_COOKIE_HTTP_ONLY", True),
        "secure": settings.SIMPLE_JWT.get("AUTH_COOKIE_SECURE", not settings.DEBUG),
        "samesite": settings.SIMPLE_JWT.get("AUTH_COOKIE_SAMESITE", "Lax"),
        "path": settings.SIMPLE_JWT.get("AUTH_COOKIE_PATH", "/"),
    }
    access_lifetime = settings.SIMPLE_JWT.get("ACCESS_TOKEN_LIFETIME")
    refresh_lifetime = settings.SIMPLE_JWT.get("REFRESH_TOKEN_LIFETIME")

    response.set_cookie(
        settings.SIMPLE_JWT.get("AUTH_COOKIE", "access_token"),
        access_token,
        max_age=int(access_lifetime.total_seconds()) if access_lifetime else 900,
        **cookie_kwargs,
    )
    response.set_cookie(
        settings.SIMPLE_JWT.get("AUTH_COOKIE_REFRESH", "refresh_token"),
        refresh_token,
        max_age=int(refresh_lifetime.total_seconds()) if refresh_lifetime else 604800,
        **cookie_kwargs,
    )
    return response


@api_view(["POST"])
@permission_classes([AllowAny])
def otp_request_view(request):
    """POST /api/v1/auth/otp/request"""
    serializer = OTPRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    ip = _get_client_ip(request)
    result = request_otp(
        phone_input=serializer.validated_data.get("phone", ""),
        email_input=serializer.validated_data.get("email", ""),
        client_ip=ip,
    )
    return Response(result, status=status.HTTP_200_OK)


@api_view(["POST"])
@permission_classes([AllowAny])
def otp_verify_view(request):
    """POST /api/v1/auth/otp/verify"""
    serializer = OTPVerifySerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    ip = _get_client_ip(request)
    ua = request.META.get("HTTP_USER_AGENT", "")
    guest_token = request.headers.get("X-Guest-Token") or request.COOKIES.get("guest_bag_token")

    result = verify_otp(
        phone_input=serializer.validated_data.get("phone", ""),
        email_input=serializer.validated_data.get("email", ""),
        otp_input=serializer.validated_data["otp"],
        client_ip=ip,
        user_agent=ua,
        guest_token=guest_token,
    )
    user = result["user"]
    resp_data = {
        "status": "success",
        "created": result["created"],
        "user": UserProfileSerializer(user).data,
        "access": result["access"],
        "refresh": result["refresh"],
    }
    response = Response(resp_data, status=status.HTTP_200_OK)
    return _set_jwt_cookies(response, result["access"], result["refresh"])


@api_view(["POST"])
@permission_classes([AllowAny])
def register_view(request):
    """POST /api/v1/auth/register
    Body: email (required), otp (from /auth/otp/request), full_name, password, optional phone.
    """
    serializer = RegisterSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    ip = _get_client_ip(request)
    ua = request.META.get("HTTP_USER_AGENT", "")
    guest_token = request.headers.get("X-Guest-Token") or request.COOKIES.get("guest_bag_token")

    result = register_with_password(
        phone_input=data.get("phone", ""),
        otp_input=data["otp"],
        password=data["password"],
        full_name=data["full_name"],
        email=data["email"],
        client_ip=ip,
        user_agent=ua,
        guest_token=guest_token,
    )
    resp_data = {
        "status": "success",
        "created": result["created"],
        "user": UserProfileSerializer(result["user"]).data,
        "access": result["access"],
        "refresh": result["refresh"],
    }
    response = Response(resp_data, status=status.HTTP_201_CREATED)
    return _set_jwt_cookies(response, result["access"], result["refresh"])


@api_view(["POST"])
@permission_classes([AllowAny])
def password_reset_view(request):
    """POST /api/v1/auth/password/reset
    Body: email (or phone), otp (from /auth/otp/request), new_password.
    """
    serializer = PasswordResetSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    reset_password_with_otp(
        phone_input=data.get("phone", ""),
        email_input=data.get("email", ""),
        otp_input=data["otp"],
        new_password=data["new_password"],
    )
    return Response({"status": "password_updated"}, status=status.HTTP_200_OK)


@api_view(["POST"])
@permission_classes([AllowAny])
def password_login_view(request):
    """POST /api/v1/auth/login"""
    serializer = PasswordLoginSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    ip = _get_client_ip(request)
    ua = request.META.get("HTTP_USER_AGENT", "")
    guest_token = request.headers.get("X-Guest-Token") or request.COOKIES.get("guest_bag_token")

    result = authenticate_password(
        phone_input=serializer.validated_data.get("phone", ""),
        email=serializer.validated_data.get("email"),
        password=serializer.validated_data["password"],
        role=serializer.validated_data.get("role", ""),
        client_ip=ip,
        user_agent=ua,
        guest_token=guest_token,
    )
    resp_data = {
        "status": "success",
        "user": UserProfileSerializer(result["user"]).data,
        "access": result["access"],
        "refresh": result["refresh"],
    }
    response = Response(resp_data, status=status.HTTP_200_OK)
    return _set_jwt_cookies(response, result["access"], result["refresh"])


@api_view(["POST"])
@permission_classes([AllowAny])
def google_login_view(request):
    """POST /api/v1/auth/google"""
    serializer = GoogleAuthSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    ip = _get_client_ip(request)
    ua = request.META.get("HTTP_USER_AGENT", "")
    guest_token = request.headers.get("X-Guest-Token") or request.COOKIES.get("guest_bag_token")

    result = authenticate_google(
        id_token=serializer.validated_data["id_token"],
        client_ip=ip,
        user_agent=ua,
        guest_token=guest_token,
    )
    resp_data = {
        "status": "success",
        "user": UserProfileSerializer(result["user"]).data,
        "access": result["access"],
        "refresh": result["refresh"],
    }
    response = Response(resp_data, status=status.HTTP_200_OK)
    return _set_jwt_cookies(response, result["access"], result["refresh"])


@api_view(["POST"])
@permission_classes([AllowAny])
def token_refresh_view(request):
    """POST /api/v1/auth/token/refresh"""
    refresh_token = request.data.get("refresh") or request.COOKIES.get(
        settings.SIMPLE_JWT.get("AUTH_COOKIE_REFRESH", "refresh_token")
    )
    if not refresh_token:
        return Response(
            {"code": "token_required", "message": "Refresh token is missing.", "details": None},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        serializer = TokenRefreshSerializer(data={"refresh": refresh_token})
        serializer.is_valid(raise_exception=True)
        access_token = serializer.validated_data["access"]
        new_refresh = serializer.validated_data.get("refresh", refresh_token)

        response = Response(
            {"access": access_token, "refresh": new_refresh}, status=status.HTTP_200_OK
        )
        return _set_jwt_cookies(response, access_token, new_refresh)
    except Exception as e:
        return Response(
            {
                "code": "token_invalid",
                "message": "Invalid or expired refresh token.",
                "details": str(e),
            },
            status=status.HTTP_401_UNAUTHORIZED,
        )


@api_view(["POST"])
@permission_classes([AllowAny])
def logout_view(request):
    """POST /api/v1/auth/logout"""
    refresh_token = request.data.get("refresh") or request.COOKIES.get(
        settings.SIMPLE_JWT.get("AUTH_COOKIE_REFRESH", "refresh_token")
    )
    if refresh_token:
        try:
            token = RefreshToken(refresh_token)
            from apps.accounts.models import UserSession

            UserSession.objects.filter(refresh_token_jti=str(token["jti"])).update(is_active=False)
            token.blacklist()
        except Exception:
            pass

    response = Response(
        {"status": "logged_out", "message": "Successfully logged out."}, status=status.HTTP_200_OK
    )
    samesite = settings.SIMPLE_JWT.get("AUTH_COOKIE_SAMESITE", "Lax")
    response.delete_cookie(
        settings.SIMPLE_JWT.get("AUTH_COOKIE", "access_token"), path="/", samesite=samesite
    )
    response.delete_cookie(
        settings.SIMPLE_JWT.get("AUTH_COOKIE_REFRESH", "refresh_token"), path="/", samesite=samesite
    )
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def sessions_list_view(request):
    """GET /api/v1/auth/sessions"""
    sessions = list_user_sessions(request.user)
    return Response(UserSessionSerializer(sessions, many=True).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def session_terminate_view(request, session_id):
    """POST /api/v1/auth/sessions/{session_id}/terminate"""
    success = terminate_user_session(request.user, session_id)
    if success:
        return Response({"status": "terminated"})
    return Response({"error": "Session not found."}, status=status.HTTP_404_NOT_FOUND)
