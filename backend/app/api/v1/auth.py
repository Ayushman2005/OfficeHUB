"""Authentication, registration, OAuth, session, and account deletion endpoints."""

from __future__ import annotations

import uuid
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Cookie, Depends, Header, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Actor, _extract_bearer_token, get_optional_actor, require_user
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import AuthenticationError, ValidationError
from app.core.rate_limit import limiter
from app.core.security import (
    ACCESS_COOKIE_NAME,
    GUEST_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    clear_auth_cookies,
    decode_access_token,
    decode_refresh_token,
    generate_opaque_token,
    set_auth_cookies,
    sign_guest_session_id,
    verify_guest_session_token,
)
from app.models.user import User, UserPreferences, UserSession
from app.schemas.auth import (
    AuthResponse,
    ChangePasswordRequest,
    EmailTokenRequest,
    FirebaseGoogleAuthRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    SessionOut,
    UserOut,
    UserPreferencesOut,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "0.0.0.0"


async def _serialize_user(db: AsyncSession, user: User) -> UserOut:
    prefs = (await db.execute(select(UserPreferences).where(UserPreferences.user_id == user.id))).scalar_one_or_none()
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        avatar_url=user.avatar_url,
        role=user.role,
        auth_provider=user.auth_provider,
        email_verified=user.email_verified,
        is_active=user.is_active,
        storage_used_bytes=user.storage_used_bytes,
        created_at=user.created_at,
        preferences=UserPreferencesOut(
            theme=prefs.theme,
            ai_consent_granted=prefs.ai_consent_granted,
            default_ai_provider=prefs.default_ai_provider,
            retention_minutes=prefs.retention_minutes,
            extra_settings=prefs.extra_settings,
        )
        if prefs
        else None,
    )


@router.post("/register", response_model=AuthResponse, status_code=201)
@limiter.limit("10/minute")
async def register(
    request: Request,
    response: Response,
    payload: RegisterRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    service = AuthService(settings)
    user, access, refresh, verify_token = await service.register(
        db,
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        user_agent=request.headers.get("user-agent", "unknown"),
        ip_address=_client_ip(request),
    )
    set_auth_cookies(response, access_token=access, refresh_token=refresh, settings=settings)
    return AuthResponse(
        user=await _serialize_user(db, user),
        access_token=access,
        verification_token_preview=verify_token if settings.APP_ENV in {"development", "test"} else None,
    )


@router.post("/login", response_model=AuthResponse)
@limiter.limit("20/minute")
async def login(
    request: Request,
    response: Response,
    payload: LoginRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    service = AuthService(settings)
    user, access, refresh = await service.login(
        db,
        email=payload.email,
        password=payload.password,
        user_agent=request.headers.get("user-agent", "unknown"),
        ip_address=_client_ip(request),
    )
    set_auth_cookies(response, access_token=access, refresh_token=refresh, settings=settings)
    return AuthResponse(user=await _serialize_user(db, user), access_token=access)


@router.post("/refresh", response_model=AuthResponse)
async def refresh_session(
    request: Request,
    response: Response,
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    if not refresh_cookie:
        raise AuthenticationError("Refresh cookie is missing.")
    service = AuthService(settings)
    user, access, refresh = await service.refresh_tokens(
        db,
        raw_refresh_token=refresh_cookie,
        user_agent=request.headers.get("user-agent", "unknown"),
        ip_address=_client_ip(request),
    )
    set_auth_cookies(response, access_token=access, refresh_token=refresh, settings=settings)
    return AuthResponse(user=await _serialize_user(db, user), access_token=access)


@router.post("/logout")
async def logout(
    response: Response,
    authorization: str | None = Header(default=None),
    access_cookie: str | None = Cookie(default=None, alias=ACCESS_COOKIE_NAME),
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    sid: uuid.UUID | None = None
    if refresh_cookie:
        try:
            payload = decode_refresh_token(refresh_cookie, settings)
            sid = uuid.UUID(str(payload["sid"]))
        except Exception:
            sid = None
    if sid is None:
        raw_access = _extract_bearer_token(authorization) or access_cookie
        if raw_access:
            try:
                payload = decode_access_token(raw_access, settings)
                sid = uuid.UUID(str(payload["sid"]))
            except Exception:
                sid = None
    if sid is not None:
        sess = (await db.execute(select(UserSession).where(UserSession.id == sid))).scalar_one_or_none()
        if sess:
            sess.revoked = True
            await db.commit()
    clear_auth_cookies(response)
    return {"status": "logged_out"}


@router.post("/guest")
async def init_guest_session(
    request: Request,
    response: Response,
    guest_cookie: str | None = Cookie(default=None, alias=GUEST_COOKIE_NAME),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    raw_token = request.headers.get("X-Guest-Session") or guest_cookie
    if verify_guest_session_token(raw_token, settings):
        signed_token = raw_token  # type: ignore[assignment]
    else:
        signed_token = sign_guest_session_id(settings=settings)
    response.set_cookie(
        key=GUEST_COOKIE_NAME,
        value=signed_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=86400,
        path="/",
    )
    return {"guest_session_id": signed_token}


@router.get("/me")
async def get_me(
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    if not actor.user:
        return {"authenticated": False, "guest_session_id": actor.guest_session_id, "user": None}
    return {"authenticated": True, "user": await _serialize_user(db, actor.user)}


@router.post("/verify-email")
@limiter.limit("10/minute")
async def verify_email(
    request: Request,
    payload: EmailTokenRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    user = await AuthService(settings).verify_email(db, payload.token)
    return {"verified": True, "email": user.email}


@router.post("/forgot-password")
@limiter.limit("5/minute")
async def forgot_password(
    request: Request,
    payload: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    token = await AuthService(settings).request_password_reset(db, payload.email)
    return {
        "message": "If an account exists for that email, reset instructions have been issued.",
        "reset_token_preview": token if settings.APP_ENV in {"development", "test"} else None,
    }


@router.post("/reset-password")
@limiter.limit("10/minute")
async def reset_password(
    request: Request,
    payload: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    await AuthService(settings).reset_password(db, token=payload.token, new_password=payload.new_password)
    return {"status": "password_reset_complete"}


@router.post("/change-password")
async def change_password(
    payload: ChangePasswordRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    await AuthService(settings).change_password(
        db, user=user, current_password=payload.current_password, new_password=payload.new_password
    )
    return {"status": "password_updated"}


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> list[UserSession]:
    rows = (
        await db.execute(
            select(UserSession)
            .where(UserSession.user_id == user.id)
            .order_by(UserSession.created_at.desc())
        )
    ).scalars().all()
    return list(rows)


@router.delete("/sessions/{session_id}")
async def revoke_session(
    session_id: uuid.UUID,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    await AuthService(settings).revoke_session(db, user_id=user.id, session_id=session_id)
    return {"status": "revoked"}


@router.delete("/account")
async def delete_account(
    response: Response,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    await AuthService(settings).delete_account(db, user=user)
    clear_auth_cookies(response)
    return {"status": "account_deleted"}


@router.get("/google/login")
async def google_login(response: Response, settings: Settings = Depends(get_settings)) -> dict[str, str]:
    if not settings.google_oauth_enabled:
        raise ValidationError("Google OAuth is not configured on this server.")
    state = generate_opaque_token(24)
    response.set_cookie(
        key="officehub_oauth_state",
        value=state,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        max_age=600,
        path="/api/v1/auth/google",
    )
    params = urlencode(
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": settings.GOOGLE_REDIRECT_URI,
            "response_type": "code",
            "scope": "openid email profile",
            "access_type": "offline",
            "prompt": "select_account",
            "state": state,
        }
    )
    return {"authorization_url": f"https://accounts.google.com/o/oauth2/v2/auth?{params}"}


@router.get("/google/callback")
async def google_callback(
    request: Request,
    code: str = Query(...),
    state: str = Query(...),
    oauth_state: str | None = Cookie(default=None, alias="officehub_oauth_state"),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    if not settings.google_oauth_enabled:
        raise ValidationError("Google OAuth is not configured on this server.")
    if not oauth_state or oauth_state != state:
        raise AuthenticationError("Invalid or expired OAuth state parameter.")
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            token_resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "redirect_uri": settings.GOOGLE_REDIRECT_URI,
                    "grant_type": "authorization_code",
                },
            )
            token_resp.raise_for_status()
            tokens = token_resp.json()
            access_tok = tokens.get("access_token")
            if not access_tok:
                raise AuthenticationError("Google OAuth token exchange did not return an access token.")
            userinfo_resp = await client.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": f"Bearer {access_tok}"},
            )
            userinfo_resp.raise_for_status()
            profile = userinfo_resp.json()
    except httpx.HTTPError as exc:
        raise AuthenticationError("Failed to authenticate with Google OAuth provider.") from exc

    email = str(profile.get("email") or "").strip().lower()
    sub = str(profile.get("sub") or "").strip()
    if not email or not sub or not profile.get("email_verified"):
        raise AuthenticationError("Google account must provide a verified email address.")

    _user, access, refresh, _is_new = await AuthService(settings).login_or_create_oauth_user(
        db,
        email=email,
        full_name=profile.get("name", ""),
        oauth_sub=sub,
        avatar_url=profile.get("picture"),
        user_agent=request.headers.get("user-agent", "unknown"),
        ip_address=_client_ip(request),
    )
    redirect = RedirectResponse(url=f"{settings.FRONTEND_URL}/dashboard", status_code=302)
    redirect.delete_cookie("officehub_oauth_state", path="/api/v1/auth/google")
    set_auth_cookies(redirect, access_token=access, refresh_token=refresh, settings=settings)
    return redirect


@router.get("/firebase/config")
async def firebase_config(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    """Return public Firebase Web SDK configuration when configured."""
    return {
        "enabled": settings.firebase_auth_enabled,
        "config": settings.firebase_web_config,
    }


@router.post("/firebase/google", response_model=AuthResponse)
@limiter.limit("20/minute")
async def firebase_google_auth(
    request: Request,
    response: Response,
    payload: FirebaseGoogleAuthRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    """Verify Firebase Google Sign-In token for both login and new account registration."""
    user, access, refresh, is_new = await AuthService(settings).authenticate_with_firebase_google(
        db,
        raw_id_token=payload.id_token,
        user_agent=request.headers.get("user-agent", "unknown"),
        ip_address=_client_ip(request),
    )
    set_auth_cookies(response, access_token=access, refresh_token=refresh, settings=settings)
    return AuthResponse(
        user=await _serialize_user(db, user),
        access_token=access,
        is_new_user=is_new,
    )
