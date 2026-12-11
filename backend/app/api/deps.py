"""FastAPI authentication, RBAC, and guest-session dependencies."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Cookie, Depends, Header, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import AuthenticationError, AuthorizationError
from app.core.security import (
    ACCESS_COOKIE_NAME,
    GUEST_COOKIE_NAME,
    decode_access_token,
    generate_opaque_token,
)
from app.models.user import User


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


async def get_optional_actor(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    authorization: str | None = Header(default=None),
    access_cookie: str | None = Cookie(default=None, alias=ACCESS_COOKIE_NAME),
    guest_cookie: str | None = Cookie(default=None, alias=GUEST_COOKIE_NAME),
) -> Actor:
    """Resolve authenticated user via Bearer/cookie, or ensure an isolated guest_session_id."""
    token = _extract_bearer_token(authorization) or access_cookie
    if token:
        payload = decode_access_token(token, settings)
        user_id = uuid.UUID(str(payload["sub"]))
        user = (await db.execute(select(User).where(User.id == user_id, User.is_active.is_(True)))).scalar_one_or_none()
        if not user:
            raise AuthenticationError("Account is inactive or no longer exists.")
        return Actor(user=user, guest_session_id=guest_cookie)

    guest_id = request.headers.get("X-Guest-Session") or guest_cookie
    if not guest_id:
        guest_id = f"gst_{generate_opaque_token(16)}"
        response.set_cookie(
            key=GUEST_COOKIE_NAME,
            value=guest_id,
            httponly=True,
            secure=settings.COOKIE_SECURE,
            samesite=settings.COOKIE_SAMESITE,
            max_age=86400,
            path="/",
        )
    return Actor(user=None, guest_session_id=guest_id)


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
