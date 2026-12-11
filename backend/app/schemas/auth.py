"""Authentication, user profile, session, and preferences schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=120)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class FirebaseGoogleAuthRequest(BaseModel):
    id_token: str = Field(min_length=20, max_length=16384)
    mode: Literal["login", "register"] = "login"


class EmailTokenRequest(BaseModel):
    token: str = Field(min_length=10, max_length=1024)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=1024)
    new_password: str = Field(min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(default="", max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UserProfileUpdate(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    avatar_url: str | None = Field(default=None, max_length=500)


class UserPreferencesUpdate(BaseModel):
    theme: Literal["light", "dark", "system"] | None = None
    ai_consent_granted: bool | None = None
    default_ai_provider: str | None = Field(default=None, max_length=32)
    retention_minutes: int | None = Field(default=None, ge=5, le=1440)
    extra_settings: dict[str, Any] | None = None


class UserPreferencesOut(BaseModel):
    theme: str
    ai_consent_granted: bool
    default_ai_provider: str
    retention_minutes: int
    extra_settings: dict[str, Any]


class UserOut(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    avatar_url: str | None = None
    role: str
    auth_provider: str
    email_verified: bool
    is_active: bool
    storage_used_bytes: int
    created_at: datetime
    preferences: UserPreferencesOut | None = None

    model_config = {"from_attributes": True}


class AuthResponse(BaseModel):
    user: UserOut
    access_token: str
    token_type: str = "bearer"
    verification_token_preview: str | None = None
    is_new_user: bool = False


class SessionOut(BaseModel):
    id: uuid.UUID
    user_agent: str
    ip_address: str
    expires_at: datetime
    last_used_at: datetime
    revoked: bool
    created_at: datetime

    model_config = {"from_attributes": True}
