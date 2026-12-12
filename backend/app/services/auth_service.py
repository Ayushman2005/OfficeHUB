"""Authentication, session management, email verification, password reset, and user lifecycle service."""

from __future__ import annotations

import asyncio
import inspect
import shutil
import uuid
from datetime import timedelta, timezone

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import utcnow
from app.core.exceptions import AuthenticationError, ConflictError, NotFoundError, ValidationError
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    create_purpose_token,
    create_refresh_token,
    decode_purpose_token,
    decode_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.admin import AuditLog
from app.models.ai import AIConversation, DocumentChunk
from app.models.files import ProcessingJob, SharedLink, UploadedFile
from app.models.user import User, UserPreferences, UserSession
from app.services.email_service import (
    render_officehub_email_html,
    send_email_async,
    send_sign_in_notification,
)
from app.services.storage_service import StorageService

logger = get_logger("officehub.auth")


class AuthService:
    """Handles user registration, credentials, JWT/session issuance, and account management."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def bootstrap_admin(self, db: AsyncSession) -> None:
        """Create initial admin user if configured and absent (non-fatal if email already exists)."""
        email = self.settings.BOOTSTRAP_ADMIN_EMAIL.strip().lower()
        if not email or not self.settings.BOOTSTRAP_ADMIN_PASSWORD:
            return
        existing = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if existing:
            return
        admin = User(
            email=email,
            password_hash=hash_password(self.settings.BOOTSTRAP_ADMIN_PASSWORD),
            full_name="OfficeHub Admin",
            role="admin",
            auth_provider="local",
            email_verified=True,
            is_active=True,
        )
        db.add(admin)
        await db.flush()
        db.add(UserPreferences(user_id=admin.id))
        await db.commit()

    async def register(
        self,
        db: AsyncSession,
        *,
        email: str,
        password: str,
        full_name: str,
        user_agent: str = "unknown",
        ip_address: str = "0.0.0.0",
    ) -> tuple[User, str, str, str]:
        """Register a local user, create default preferences, issue tokens and verification token."""
        normalized_email = email.strip().lower()
        existing = (await db.execute(select(User).where(User.email == normalized_email))).scalar_one_or_none()
        if existing:
            raise ConflictError("An account with this email address already exists.")

        user = User(
            email=normalized_email,
            password_hash=hash_password(password),
            full_name=full_name.strip() or normalized_email.split("@")[0],
            role="user",
            auth_provider="local",
            email_verified=False,
            is_active=True,
        )
        db.add(user)
        await db.flush()
        db.add(UserPreferences(user_id=user.id))

        verify_token = create_purpose_token(
            subject=str(user.id),
            purpose="email_verify",
            expires_minutes=1440,
            settings=self.settings,
        )
        verify_url = f"{self.settings.FRONTEND_URL.rstrip('/')}/verify-email?token={verify_token}"
        verify_html = render_officehub_email_html(
            badge="Verify Email",
            title="Verify your OfficeHub email",
            greeting=f"Welcome to OfficeHub, {user.full_name}",
            intro="Confirm your email address to secure your personal workspace, favorites, and processing history.",
            cta_label="Verify Email Address",
            cta_url=verify_url,
            details=[("Account", normalized_email)],
            frontend_url=self.settings.FRONTEND_URL,
        )
        await send_email_async(
            normalized_email,
            "Verify your OfficeHub email",
            f"Verify your account at: {verify_url}",
            self.settings,
            html_body=verify_html,
            template_params={
                "to_name": user.full_name,
                "badge": "Verify Email",
                "title": "Verify your OfficeHub email",
                "action_url": verify_url,
            },
        )

        access_token, refresh_token = await self._create_session_tokens(
            db, user=user, user_agent=user_agent, ip_address=ip_address
        )
        db.add(
            AuditLog(
                actor_user_id=user.id,
                event_type="auth.register",
                target_type="user",
                target_id=str(user.id),
                ip_address=ip_address,
            )
        )
        await db.commit()
        await db.refresh(user)
        return user, access_token, refresh_token, verify_token

    async def login(
        self,
        db: AsyncSession,
        *,
        email: str,
        password: str,
        user_agent: str = "unknown",
        ip_address: str = "0.0.0.0",
    ) -> tuple[User, str, str]:
        """Authenticate local user credentials and establish a new session."""
        normalized_email = email.strip().lower()
        user = (await db.execute(select(User).where(User.email == normalized_email))).scalar_one_or_none()
        if not user or not user.password_hash or not verify_password(password, user.password_hash):
            raise AuthenticationError("Invalid email or password.")
        if not user.is_active:
            raise AuthenticationError("This account has been deactivated.")

        user.last_login_at = utcnow()
        access_token, refresh_token = await self._create_session_tokens(
            db, user=user, user_agent=user_agent, ip_address=ip_address
        )
        db.add(
            AuditLog(
                actor_user_id=user.id,
                event_type="auth.login",
                target_type="user",
                target_id=str(user.id),
                ip_address=ip_address,
            )
        )
        await db.commit()
        await db.refresh(user)
        await send_sign_in_notification(
            to_email=user.email,
            full_name=user.full_name,
            auth_provider="local",
            ip_address=ip_address,
            user_agent=user_agent,
            signed_in_at=user.last_login_at,
            settings=self.settings,
        )
        return user, access_token, refresh_token

    async def login_or_create_oauth_user(
        self,
        db: AsyncSession,
        *,
        email: str,
        full_name: str,
        oauth_sub: str,
        avatar_url: str | None = None,
        auth_provider: str = "google",
        user_agent: str = "unknown",
        ip_address: str = "0.0.0.0",
    ) -> tuple[User, str, str, bool]:
        """Authenticate or provision user verified by Google OAuth or Firebase Google Sign-In."""
        normalized_email = email.strip().lower()
        user = (await db.execute(select(User).where(User.email == normalized_email))).scalar_one_or_none()
        is_new = False
        if user is None:
            is_new = True
            user = User(
                email=normalized_email,
                full_name=full_name or normalized_email.split("@")[0],
                avatar_url=avatar_url,
                role="user",
                auth_provider=auth_provider,
                oauth_sub=oauth_sub,
                email_verified=True,
                is_active=True,
            )
            db.add(user)
            await db.flush()
            db.add(UserPreferences(user_id=user.id))
        else:
            if not user.is_active:
                raise AuthenticationError("This account has been deactivated.")
            was_verified = user.email_verified
            user.email_verified = True
            if not was_verified:
                # Prevent pre-registration hijack where attacker created unverified local password first
                user.password_hash = None
                user.auth_provider = auth_provider
                existing_sessions = (
                    await db.execute(select(UserSession).where(UserSession.user_id == user.id))
                ).scalars().all()
                for sess in existing_sessions:
                    sess.revoked = True
            if not user.oauth_sub:
                user.oauth_sub = oauth_sub
            if avatar_url and not user.avatar_url:
                user.avatar_url = avatar_url

        user.last_login_at = utcnow()
        access_token, refresh_token = await self._create_session_tokens(
            db, user=user, user_agent=user_agent, ip_address=ip_address
        )
        db.add(
            AuditLog(
                actor_user_id=user.id,
                event_type=f"auth.{auth_provider}",
                target_type="user",
                target_id=str(user.id),
                ip_address=ip_address,
            )
        )
        await db.commit()
        await db.refresh(user)
        await send_sign_in_notification(
            to_email=user.email,
            full_name=user.full_name,
            auth_provider=auth_provider,
            ip_address=ip_address,
            user_agent=user_agent,
            signed_in_at=user.last_login_at,
            settings=self.settings,
        )
        return user, access_token, refresh_token, is_new

    async def authenticate_with_firebase_google(
        self,
        db: AsyncSession,
        *,
        raw_id_token: str,
        user_agent: str = "unknown",
        ip_address: str = "0.0.0.0",
    ) -> tuple[User, str, str, bool]:
        """Verify Firebase ID token for Google Sign-In and issue OfficeHub session tokens."""
        project_id = self.settings.FIREBASE_PROJECT_ID.strip()
        if not project_id:
            raise ValidationError("Firebase Authentication is not configured (FIREBASE_PROJECT_ID missing).")

        try:
            verify_fn = google_id_token.verify_firebase_token
            req = google_requests.Request()
            if "clock_skew_in_seconds" in inspect.signature(verify_fn).parameters:
                claims = await asyncio.to_thread(
                    verify_fn,
                    raw_id_token,
                    req,
                    audience=project_id,
                    clock_skew_in_seconds=60,
                )
            else:
                claims = await asyncio.to_thread(
                    verify_fn,
                    raw_id_token,
                    req,
                    audience=project_id,
                )
        except Exception as exc:
            logger.warning(
                "Firebase Google ID token verification failed",
                extra={"extra_data": {"error_type": type(exc).__name__, "detail": str(exc)[:300]}},
            )
            raise AuthenticationError("Invalid or expired Firebase Google ID token.") from exc

        email = str(claims.get("email") or "").strip().lower()
        if not email or not claims.get("email_verified"):
            raise AuthenticationError("Google account must provide a verified email address.")

        uid = str(claims.get("sub") or claims.get("user_id") or "")
        if not uid:
            raise AuthenticationError("Firebase token missing subject identifier.")

        return await self.login_or_create_oauth_user(
            db,
            email=email,
            full_name=str(claims.get("name") or ""),
            oauth_sub=uid,
            avatar_url=claims.get("picture"),
            auth_provider="firebase-google",
            user_agent=user_agent,
            ip_address=ip_address,
        )

    async def refresh_tokens(
        self,
        db: AsyncSession,
        *,
        raw_refresh_token: str,
        user_agent: str = "unknown",
        ip_address: str = "0.0.0.0",
    ) -> tuple[User, str, str]:
        """Verify and rotate refresh token on an active session."""
        try:
            payload = decode_refresh_token(raw_refresh_token, self.settings)
            session_id = uuid.UUID(str(payload["sid"]))
            user_id = uuid.UUID(str(payload["sub"]))
        except (ValueError, KeyError) as exc:
            raise AuthenticationError("Invalid refresh token payload.") from exc

        session = (
            await db.execute(select(UserSession).where(UserSession.id == session_id, UserSession.user_id == user_id))
        ).scalar_one_or_none()
        if not session or session.revoked or session.refresh_token_hash != hash_token(raw_refresh_token):
            raise AuthenticationError("Session is invalid or has been revoked.")
        expires_at = session.expires_at if session.expires_at.tzinfo else session.expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= utcnow():
            raise AuthenticationError("Refresh session has expired.")

        user = (await db.execute(select(User).where(User.id == user_id, User.is_active.is_(True)))).scalar_one_or_none()
        if not user:
            raise AuthenticationError("User account is inactive or unavailable.")

        new_access = create_access_token(
            subject=str(user.id), role=user.role, session_id=str(session.id), settings=self.settings
        )
        new_refresh = create_refresh_token(
            subject=str(user.id), session_id=str(session.id), settings=self.settings
        )
        session.refresh_token_hash = hash_token(new_refresh)
        session.last_used_at = utcnow()
        session.expires_at = utcnow() + timedelta(days=self.settings.REFRESH_TOKEN_EXPIRE_DAYS)
        session.user_agent = user_agent[:255]
        session.ip_address = ip_address[:64]
        await db.commit()
        return user, new_access, new_refresh

    async def revoke_session(self, db: AsyncSession, *, user_id: uuid.UUID, session_id: uuid.UUID) -> None:
        session = (
            await db.execute(select(UserSession).where(UserSession.id == session_id, UserSession.user_id == user_id))
        ).scalar_one_or_none()
        if not session:
            raise NotFoundError("Session not found.")
        session.revoked = True
        await db.commit()

    async def verify_email(self, db: AsyncSession, token: str) -> User:
        try:
            payload = decode_purpose_token(token, "email_verify", self.settings)
            user_id = uuid.UUID(str(payload["sub"]))
        except (ValueError, KeyError) as exc:
            raise AuthenticationError("Invalid verification token.") from exc
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if not user:
            raise NotFoundError("User account not found.")
        user.email_verified = True
        await db.commit()
        await db.refresh(user)
        return user

    async def request_password_reset(self, db: AsyncSession, email: str) -> str | None:
        normalized_email = email.strip().lower()
        user = (await db.execute(select(User).where(User.email == normalized_email))).scalar_one_or_none()
        if not user:
            return None
        reset_token = create_purpose_token(
            subject=str(user.id),
            purpose="password_reset",
            expires_minutes=30,
            settings=self.settings,
        )
        reset_url = f"{self.settings.FRONTEND_URL.rstrip('/')}/reset-password?token={reset_token}"
        reset_html = render_officehub_email_html(
            badge="Password Reset",
            title="Reset your OfficeHub password",
            greeting=f"Hello {user.full_name}",
            intro="We received a request to reset your OfficeHub password. This link expires in 30 minutes.",
            cta_label="Reset Password",
            cta_url=reset_url,
            details=[("Account", normalized_email)],
            footer_note="If you didn't request a password reset, you can safely ignore this message.",
            frontend_url=self.settings.FRONTEND_URL,
        )
        await send_email_async(
            normalized_email,
            "Reset your OfficeHub password",
            f"Reset your password at: {reset_url}",
            self.settings,
            html_body=reset_html,
            template_params={
                "to_name": user.full_name,
                "badge": "Password Reset",
                "title": "Reset your OfficeHub password",
                "action_url": reset_url,
            },
        )
        return reset_token

    async def reset_password(self, db: AsyncSession, *, token: str, new_password: str) -> None:
        try:
            payload = decode_purpose_token(token, "password_reset", self.settings)
            user_id = uuid.UUID(str(payload["sub"]))
        except (ValueError, KeyError) as exc:
            raise AuthenticationError("Invalid password reset token.") from exc
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if not user:
            raise NotFoundError("User account not found.")
        user.password_hash = hash_password(new_password)
        # Revoke all active sessions after password reset
        sessions = (await db.execute(select(UserSession).where(UserSession.user_id == user.id))).scalars().all()
        for sess in sessions:
            sess.revoked = True
        await db.commit()

    async def change_password(
        self, db: AsyncSession, *, user: User, current_password: str, new_password: str
    ) -> None:
        if not user.password_hash:
            raise ValidationError("Passwordless OAuth accounts must set a password via Reset Password.")
        if not verify_password(current_password, user.password_hash):
            raise ValidationError("Current password is incorrect.")
        user.password_hash = hash_password(new_password)
        sessions = (await db.execute(select(UserSession).where(UserSession.user_id == user.id))).scalars().all()
        for sess in sessions:
            sess.revoked = True
        await db.commit()

    async def delete_account(self, db: AsyncSession, *, user: User) -> None:
        user_file_ids = (
            await db.execute(select(UploadedFile.id).where(UploadedFile.user_id == user.id))
        ).scalars().all()
        if user_file_ids:
            await db.execute(delete(DocumentChunk).where(DocumentChunk.file_id.in_(user_file_ids)))
            await db.execute(delete(SharedLink).where(SharedLink.file_id.in_(user_file_ids)))
        await db.execute(delete(AIConversation).where(AIConversation.user_id == user.id))
        await db.execute(delete(ProcessingJob).where(ProcessingJob.user_id == user.id))
        await db.execute(delete(UploadedFile).where(UploadedFile.user_id == user.id))
        user_storage = StorageService(self.settings).root / "users" / str(user.id)
        if user_storage.exists():
            await asyncio.to_thread(shutil.rmtree, user_storage, ignore_errors=True)
        await db.delete(user)
        await db.commit()

    async def _create_session_tokens(
        self,
        db: AsyncSession,
        *,
        user: User,
        user_agent: str,
        ip_address: str,
    ) -> tuple[str, str]:
        session_id = uuid.uuid4()
        access_token = create_access_token(
            subject=str(user.id), role=user.role, session_id=str(session_id), settings=self.settings
        )
        refresh_token = create_refresh_token(
            subject=str(user.id), session_id=str(session_id), settings=self.settings
        )
        db.add(
            UserSession(
                id=session_id,
                user_id=user.id,
                refresh_token_hash=hash_token(refresh_token),
                user_agent=user_agent[:255],
                ip_address=ip_address[:64],
                expires_at=utcnow() + timedelta(days=self.settings.REFRESH_TOKEN_EXPIRE_DAYS),
            )
        )
        return access_token, refresh_token
