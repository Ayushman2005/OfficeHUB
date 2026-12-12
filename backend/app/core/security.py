"""Security utilities: Argon2id password hashing, JWT tokens, HTTP-only cookies, and security headers."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Response
from pwdlib import PasswordHash
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response as StarletteResponse

from app.core.config import Settings, get_settings
from app.core.exceptions import AuthenticationError

_password_hash = PasswordHash.recommended()

ACCESS_COOKIE_NAME = "officehub_access"
REFRESH_COOKIE_NAME = "officehub_refresh"
GUEST_COOKIE_NAME = "officehub_guest"


def hash_password(password: str) -> str:
    """Hash plaintext password using Argon2id."""
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify plaintext password against stored Argon2id hash."""
    if not password_hash:
        return False
    try:
        return _password_hash.verify(password, password_hash)
    except Exception:
        return False


def hash_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest for storing refresh/reset/share tokens safely."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate a URL-safe cryptographically random token."""
    return secrets.token_urlsafe(nbytes)


_GUEST_ID_RE = re.compile(r"^gst_[A-Za-z0-9_-]{16,64}$")


def sign_guest_session_id(raw_id: str | None = None, settings: Settings | None = None) -> str:
    """Create and HMAC-sign an isolated guest session token."""
    cfg = settings or get_settings()
    gid = raw_id or f"gst_{generate_opaque_token(16)}"
    sig = hmac.new(cfg.SECRET_KEY.encode("utf-8"), gid.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    return f"{gid}.{sig}"


def verify_guest_session_token(token: str | None, settings: Settings | None = None) -> str | None:
    """Verify HMAC signature on a guest session cookie/header; returns raw guest ID or None."""
    if not token or "." not in token:
        return None
    gid, sig = token.rsplit(".", 1)
    if not _GUEST_ID_RE.match(gid):
        return None
    cfg = settings or get_settings()
    expected = hmac.new(cfg.SECRET_KEY.encode("utf-8"), gid.encode("utf-8"), hashlib.sha256).hexdigest()[:24]
    if not hmac.compare_digest(sig, expected):
        return None
    return gid


def create_access_token(
    *,
    subject: str,
    role: str,
    session_id: str,
    settings: Settings | None = None,
) -> str:
    """Mint signed short-lived JWT access token."""
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "sid": session_id,
        "type": "access",
        "jti": secrets.token_hex(12),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=cfg.ACCESS_TOKEN_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, cfg.JWT_ACCESS_SECRET, algorithm="HS256")


def create_refresh_token(
    *,
    subject: str,
    session_id: str,
    settings: Settings | None = None,
) -> str:
    """Mint signed refresh JWT token tied to a user_sessions record."""
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "sid": session_id,
        "type": "refresh",
        "jti": secrets.token_hex(16),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=cfg.REFRESH_TOKEN_EXPIRE_DAYS)).timestamp()),
    }
    return jwt.encode(payload, cfg.JWT_REFRESH_SECRET, algorithm="HS256")


def create_purpose_token(
    *,
    subject: str,
    purpose: str,
    expires_minutes: int = 60,
    settings: Settings | None = None,
) -> str:
    """Mint single-purpose token for email verification or password reset."""
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "purpose": purpose,
        "jti": secrets.token_hex(12),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expires_minutes)).timestamp()),
    }
    return jwt.encode(payload, cfg.SECRET_KEY, algorithm="HS256")


def decode_access_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    """Decode and validate an access token."""
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(token, cfg.JWT_ACCESS_SECRET, algorithms=["HS256"])
        if payload.get("type") != "access":
            raise AuthenticationError("Invalid access token type.")
        return payload
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Access token has expired.") from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid access token.") from exc


def decode_refresh_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    """Decode and validate a refresh token."""
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(token, cfg.JWT_REFRESH_SECRET, algorithms=["HS256"])
        if payload.get("type") != "refresh":
            raise AuthenticationError("Invalid refresh token type.")
        return payload
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Refresh token has expired.") from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid refresh token.") from exc


def decode_purpose_token(token: str, expected_purpose: str, settings: Settings | None = None) -> dict[str, Any]:
    """Decode and validate a verification or password reset token."""
    cfg = settings or get_settings()
    try:
        payload = jwt.decode(token, cfg.SECRET_KEY, algorithms=["HS256"])
        if payload.get("purpose") != expected_purpose:
            raise AuthenticationError("Token purpose mismatch.")
        return payload
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Verification link has expired.") from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid verification token.") from exc


def set_auth_cookies(
    response: Response,
    *,
    access_token: str,
    refresh_token: str,
    settings: Settings | None = None,
) -> None:
    """Attach HTTP-only authentication cookies to browser responses."""
    cfg = settings or get_settings()
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        secure=cfg.COOKIE_SECURE,
        samesite=cfg.COOKIE_SAMESITE,
        max_age=cfg.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=cfg.COOKIE_SECURE,
        samesite=cfg.COOKIE_SAMESITE,
        max_age=cfg.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/v1/auth",
    )


def clear_auth_cookies(response: Response, settings: Settings | None = None) -> None:
    """Clear HTTP-only auth cookies on logout or account deletion."""
    cfg = settings or get_settings()
    response.delete_cookie(
        key=ACCESS_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=cfg.COOKIE_SECURE,
        samesite=cfg.COOKIE_SAMESITE,
    )
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/api/v1/auth",
        httponly=True,
        secure=cfg.COOKIE_SECURE,
        samesite=cfg.COOKIE_SAMESITE,
    )


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach defensive security headers to all HTTP responses."""

    async def dispatch(self, request: Request, call_next) -> StarletteResponse:
        response: StarletteResponse = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("X-XSS-Protection", "1; mode=block")
        return response
