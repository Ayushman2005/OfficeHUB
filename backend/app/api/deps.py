"""FastAPI authentication, RBAC, and signed guest-session dependencies."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timezone

from fastapi import Cookie, Depends, Header, Request, Response, WebSocket
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db, utcnow
from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.security import (
    ACCESS_COOKIE_NAME,
    GUEST_COOKIE_NAME,
    decode_access_token,
    sign_guest_session_id,
    verify_guest_session_token,
)
from app.models.user import User, UserSession


@dataclass
class Actor:
    """Resolved request actor: either an authenticated User or an isolated guest session."""

    user: User | None
    guest_session_id: str | None

    @property
    def user_id(self) -> uuid.UUID | None:
        return self.user.id if self.user else None

    @property
    def is_authenticated(self) -> bool:
        return self.user is not None

    @property
    def is_admin(self) -> bool:
        return bool(self.user and self.user.role == "admin")


def _extract_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


def _as_utc(dt):
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


async def resolve_authenticated_user(
    db: AsyncSession,
    *,
    token: str,
    settings: Settings,
) -> User:
    """Decode access JWT and verify both User.is_active and non-revoked active UserSession."""
    payload = decode_access_token(token, settings)
    try:
        user_id = uuid.UUID(str(payload["sub"]))
        session_id = uuid.UUID(str(payload["sid"]))
    except (ValueError, KeyError) as exc:
        raise AuthenticationError("Invalid access token claims.") from exc

    session = (
        await db.execute(
            select(UserSession).where(
                UserSession.id == session_id,
                UserSession.user_id == user_id,
                UserSession.revoked.is_(False),
            )
        )
    ).scalar_one_or_none()
    if not session or _as_utc(session.expires_at) <= utcnow():
        raise AuthenticationError("Session has expired or been revoked.")

    user = (await db.execute(select(User).where(User.id == user_id, User.is_active.is_(True)))).scalar_one_or_none()
    if not user:
        raise AuthenticationError("Account is inactive or no longer exists.")
    return user


async def get_optional_actor(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    authorization: str | None = Header(default=None),
    access_cookie: str | None = Cookie(default=None, alias=ACCESS_COOKIE_NAME),
    guest_cookie: str | None = Cookie(default=None, alias=GUEST_COOKIE_NAME),
) -> Actor:
    """Resolve authenticated user via Bearer/cookie, or ensure a signed isolated guest_session_id."""
    verified_guest = verify_guest_session_token(
        request.headers.get("X-Guest-Session") or guest_cookie, settings
    )

    token = _extract_bearer_token(authorization) or access_cookie
    if token:
        try:
            user = await resolve_authenticated_user(db, token=token, settings=settings)
            return Actor(user=user, guest_session_id=verified_guest)
        except AuthenticationError:
            response.delete_cookie(
                ACCESS_COOKIE_NAME,
                path="/",
                httponly=True,
                secure=settings.COOKIE_SECURE,
                samesite=settings.COOKIE_SAMESITE,
            )

    if not verified_guest:
        signed_guest = sign_guest_session_id(settings=settings)
        verified_guest = verify_guest_session_token(signed_guest, settings)
        response.set_cookie(
            key=GUEST_COOKIE_NAME,
            value=signed_guest,
            httponly=True,
            secure=settings.COOKIE_SECURE,
            samesite=settings.COOKIE_SAMESITE,
            max_age=86400,
            path="/",
        )
    return Actor(user=None, guest_session_id=verified_guest)


async def resolve_ws_actor(
    websocket: WebSocket,
    db: AsyncSession,
    settings: Settings,
) -> Actor | None:
    """Authenticate a WebSocket handshake via cookies or Bearer header before accepting."""
    token = _extract_bearer_token(websocket.headers.get("authorization")) or websocket.cookies.get(
        ACCESS_COOKIE_NAME
    )
    verified_guest = verify_guest_session_token(
        websocket.headers.get("x-guest-session") or websocket.cookies.get(GUEST_COOKIE_NAME),
        settings,
    )
    if token:
        try:
            user = await resolve_authenticated_user(db, token=token, settings=settings)
            return Actor(user=user, guest_session_id=verified_guest)
        except AuthenticationError:
            return None
    if verified_guest:
        return Actor(user=None, guest_session_id=verified_guest)
    return None


async def require_user(actor: Actor = Depends(get_optional_actor)) -> User:
    """Require an authenticated active user."""
    if not actor.user:
        raise AuthenticationError("Authentication required for this resource.")
    return actor.user


async def require_admin(user: User = Depends(require_user)) -> User:
    """Require an administrator role."""
    if user.role != "admin":
        raise AuthorizationError("Administrator privileges required.")
    return user
