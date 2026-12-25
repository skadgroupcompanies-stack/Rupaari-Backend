"""Cookie and header based JWT authentication for RUPAARI."""

from typing import Optional, Tuple

from django.conf import settings
from rest_framework.request import Request
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.tokens import Token


class CookieJWTAuthentication(JWTAuthentication):
    """Extends DRF SimpleJWT to inspect both httpOnly cookies and Authorization headers."""

    # Sign-in style endpoints: an old or expired token left in the browser must not block them.
    PUBLIC_AUTH_PATHS = (
        "/auth/otp/request",
        "/auth/otp/verify",
        "/auth/register",
        "/auth/login",
        "/auth/password/reset",
        "/auth/google",
        "/auth/token/refresh",
        "/auth/logout",
    )

    def authenticate(self, request: Request) -> Optional[Tuple[object, Token]]:
        if request.path.rstrip("/").endswith(self.PUBLIC_AUTH_PATHS):
            return None

        # 1. Try standard Authorization header (Bearer <token>)
        header = self.get_header(request)
        if header is not None:
            raw_token = self.get_raw_token(header)
            if raw_token is not None:
                validated_token = self.get_validated_token(raw_token)
                return self.get_user(validated_token), validated_token

        # 2. Fall back to secure httpOnly cookie
        cookie_name = settings.SIMPLE_JWT.get("AUTH_COOKIE", "access_token")
        raw_token_cookie = request.COOKIES.get(cookie_name)
        if raw_token_cookie:
            validated_token = self.get_validated_token(raw_token_cookie)
            return self.get_user(validated_token), validated_token

        return None


try:
    from drf_spectacular.extensions import OpenApiAuthenticationExtension

    class CookieJWTAuthenticationScheme(OpenApiAuthenticationExtension):
        target_class = "apps.accounts.authentication.CookieJWTAuthentication"
        name = "rupaariCookieAuth"

        def get_security_definition(self, auto_schema):
            return {
                "type": "apiKey",
                "in": "cookie",
                "name": settings.SIMPLE_JWT.get("AUTH_COOKIE", "access_token"),
            }

except ImportError:
    pass
