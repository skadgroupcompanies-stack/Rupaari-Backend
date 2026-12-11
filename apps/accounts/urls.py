"""URL patterns for authentication and accounts."""

from django.urls import path

from apps.accounts.views import (
    google_login_view,
    logout_view,
    otp_request_view,
    otp_verify_view,
    password_login_view,
    password_reset_view,
    register_view,
    session_terminate_view,
    sessions_list_view,
    token_refresh_view,
)

urlpatterns = [
    path("otp/request", otp_request_view, name="auth-otp-request"),
    path("otp/verify", otp_verify_view, name="auth-otp-verify"),
    path("register", register_view, name="auth-register"),
    path("login", password_login_view, name="auth-login"),
    path("password/reset", password_reset_view, name="auth-password-reset"),
    path("google", google_login_view, name="auth-google"),
    path("token/refresh", token_refresh_view, name="auth-token-refresh"),
    path("logout", logout_view, name="auth-logout"),
    path("sessions", sessions_list_view, name="auth-sessions-list"),
    path(
        "sessions/<uuid:session_id>/terminate",
        session_terminate_view,
        name="auth-session-terminate",
    ),
]
