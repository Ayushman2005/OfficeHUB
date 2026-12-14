"""Application configuration and runtime capability detection."""

from __future__ import annotations

import shutil
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_soffice() -> str | None:
    """Locate LibreOffice soffice executable across PATH and common Windows/Linux paths."""
    found = shutil.which("soffice") or shutil.which("libreoffice")
    if found:
        return found
    candidates = [
        Path("C:/Program Files/LibreOffice/program/soffice.exe"),
        Path("C:/Program Files (x86)/LibreOffice/program/soffice.exe"),
        Path("/usr/bin/soffice"),
        Path("/usr/bin/libreoffice"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def _find_tesseract() -> str | None:
    """Locate Tesseract OCR executable across PATH and common Windows/Linux paths."""
    found = shutil.which("tesseract")
    if found:
        return found
    candidates = [
        Path("C:/Program Files/Tesseract-OCR/tesseract.exe"),
        Path("C:/Program Files (x86)/Tesseract-OCR/tesseract.exe"),
        Path("/usr/bin/tesseract"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def _find_ffmpeg() -> str | None:
    """Locate ffmpeg from system PATH or bundled imageio-ffmpeg wheel."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception:
        pass
    return None


class Settings(BaseSettings):
    """Central typed configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    APP_NAME: str = "OfficeHub"
    APP_ENV: Literal["development", "staging", "production", "test"] = "development"
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"
    LOG_DIR: str = "./logs"
    LOG_TO_FILE: bool = True

    SECRET_KEY: str = "dev-secret-key-change-before-production-deployment-64chars"
    JWT_ACCESS_SECRET: str = "dev-access-secret-change-before-production-deployment-64c"
    JWT_REFRESH_SECRET: str = "dev-refresh-secret-change-before-production-deployment-64"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    BACKEND_HOST: str = "0.0.0.0"
    BACKEND_PORT: int = 8000
    FRONTEND_URL: str = "http://localhost:5173"
    CORS_ORIGINS: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"

    DATABASE_URL: str = "sqlite+aiosqlite:///./officehub.db"
    USE_CELERY: bool = False
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    STORAGE_PROVIDER: Literal["local", "s3"] = "local"
    LOCAL_STORAGE_PATH: str = "./storage"
    FILE_RETENTION_MINUTES: int = 60
    MAX_UPLOAD_SIZE_MB: int = 100
    MAX_BATCH_FILES: int = 25
    MAX_ZIP_EXTRACT_MB: int = 512
    MAX_ZIP_COMPRESSION_RATIO: int = 100
    PROCESSING_TIMEOUT_SECONDS: int = 300
    MAX_WORKERS: int = 4

    S3_ENDPOINT_URL: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_BUCKET_NAME: str = "officehub-files"
    S3_REGION: str = "us-east-1"

    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = "http://localhost:8000/api/v1/auth/google/callback"

    FIREBASE_PROJECT_ID: str = ""
    FIREBASE_API_KEY: str = ""
    FIREBASE_AUTH_DOMAIN: str = ""
    FIREBASE_APP_ID: str = ""
    FIREBASE_STORAGE_BUCKET: str = ""
    FIREBASE_MESSAGING_SENDER_ID: str = ""

    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noreply@officehub.local"

    EMAILJS_SERVICE_ID: str = ""
    EMAILJS_TEMPLATE_ID: str = ""
    EMAILJS_PUBLIC_KEY: str = ""
    EMAILJS_PRIVATE_KEY: str = ""
    EMAILJS_API_URL: str = "https://api.emailjs.com/api/v1.0/email/send"

    CLAMAV_ENABLED: bool = False
    CLAMAV_HOST: str = "localhost"
    CLAMAV_PORT: int = 3310

    AI_MODULE_ENABLED: bool = True
    DEFAULT_AI_PROVIDER: str = "gemini"
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_EMBEDDING_MODEL: str = "text-embedding-3-small"

    RATE_LIMIT_DEFAULT: str = "120/minute"
    RATE_LIMIT_AUTH: str = "20/minute"
    RATE_LIMIT_AI: str = "30/minute"

    BOOTSTRAP_ADMIN_EMAIL: str = "admin@officehub.dev"
    BOOTSTRAP_ADMIN_PASSWORD: str = "AdminChangeMe123!"

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _normalize_database_url(cls, v: object) -> str:
        url = str(v).strip()
        if url.startswith("postgres://"):
            url = "postgresql+asyncpg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+asyncpg://" + url[len("postgresql://") :]
        if "sslmode=require" in url and url.startswith("postgresql+asyncpg://"):
            url = url.replace("sslmode=require", "ssl=require")
        return url

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: object) -> list[str]:
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                import json

                return list(json.loads(v))
            return [item.strip() for item in v.split(",") if item.strip()]
        if isinstance(v, list):
            return [str(item) for item in v]
        return ["http://localhost:5173"]

    @model_validator(mode="after")
    def _validate_production_secrets(self) -> Settings:
        if self.APP_ENV in {"staging", "production"}:
            dev_defaults = {
                "dev-secret-key-change-before-production-deployment-64chars",
                "dev-access-secret-change-before-production-deployment-64c",
                "dev-refresh-secret-change-before-production-deployment-64",
            }
            if (
                self.SECRET_KEY in dev_defaults
                or self.JWT_ACCESS_SECRET in dev_defaults
                or self.JWT_REFRESH_SECRET in dev_defaults
                or min(len(self.SECRET_KEY), len(self.JWT_ACCESS_SECRET), len(self.JWT_REFRESH_SECRET)) < 32
            ):
                raise ValueError("Production/staging environments require strong custom SECRET_KEY and JWT secrets (>= 32 chars).")
            if self.BOOTSTRAP_ADMIN_PASSWORD == "AdminChangeMe123!":
                raise ValueError("BOOTSTRAP_ADMIN_PASSWORD must be changed from default in staging/production.")
        return self

    @property
    def is_sqlite(self) -> bool:
        return self.DATABASE_URL.startswith("sqlite")

    @property
    def sync_database_url(self) -> str:
        url = self.DATABASE_URL
        if url.startswith("sqlite+aiosqlite"):
            return url.replace("sqlite+aiosqlite", "sqlite", 1)
        if url.startswith("postgresql+asyncpg"):
            url = url.replace("postgresql+asyncpg", "postgresql+psycopg", 1)
        elif url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
        if "ssl=require" in url and url.startswith("postgresql+psycopg://"):
            url = url.replace("ssl=require", "sslmode=require")
        return url

    @property
    def storage_root(self) -> Path:
        root = Path(self.LOCAL_STORAGE_PATH)
        root.mkdir(parents=True, exist_ok=True)
        return root.resolve()

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def google_oauth_enabled(self) -> bool:
        return bool(self.GOOGLE_CLIENT_ID and self.GOOGLE_CLIENT_SECRET)

    @property
    def firebase_auth_enabled(self) -> bool:
        return bool(self.FIREBASE_PROJECT_ID and self.FIREBASE_API_KEY)

    @property
    def firebase_web_config(self) -> dict[str, str] | None:
        if not self.firebase_auth_enabled:
            return None
        return {
            "apiKey": self.FIREBASE_API_KEY,
            "authDomain": self.FIREBASE_AUTH_DOMAIN or f"{self.FIREBASE_PROJECT_ID}.firebaseapp.com",
            "projectId": self.FIREBASE_PROJECT_ID,
            "appId": self.FIREBASE_APP_ID,
            "storageBucket": self.FIREBASE_STORAGE_BUCKET,
            "messagingSenderId": self.FIREBASE_MESSAGING_SENDER_ID,
        }

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.SMTP_HOST and self.SMTP_FROM_EMAIL)

    @property
    def emailjs_enabled(self) -> bool:
        return bool(self.EMAILJS_SERVICE_ID and self.EMAILJS_TEMPLATE_ID and self.EMAILJS_PUBLIC_KEY)

    @property
    def email_delivery_enabled(self) -> bool:
        return self.emailjs_enabled or self.smtp_enabled

    def configured_ai_providers(self) -> list[str]:
        if not self.AI_MODULE_ENABLED:
            return []
        providers: list[str] = []
        if self.GEMINI_API_KEY:
            providers.append("gemini")
        if self.GROQ_API_KEY:
            providers.append("groq")
        if self.OPENAI_API_KEY:
            providers.append("openai")
        return providers

    def runtime_capabilities(self) -> dict[str, object]:
        """Inspect host binaries and optional modules without modifying state."""
        soffice = _find_soffice()
        tesseract = _find_tesseract()
        ffmpeg = _find_ffmpeg()
        return {
            "libreoffice_available": bool(soffice),
            "office_pdf_engine": "libreoffice" if soffice else "python-reportlab-fallback",
            "tesseract_available": bool(tesseract),
            "ocr_engine": "tesseract" if tesseract else "rapidocr-onnxruntime",
            "ffmpeg_available": bool(ffmpeg),
            "ffmpeg_source": "system" if shutil.which("ffmpeg") else ("bundled-imageio" if ffmpeg else "unavailable"),
            "clamav_enabled": self.CLAMAV_ENABLED,
            "ai_module_enabled": self.AI_MODULE_ENABLED,
            "ai_providers": self.configured_ai_providers(),
            "google_oauth_enabled": self.google_oauth_enabled,
            "firebase_auth_enabled": self.firebase_auth_enabled,
            "firebase_web_config": self.firebase_web_config,
            "retention_minutes": self.FILE_RETENTION_MINUTES,
            "max_upload_size_mb": self.MAX_UPLOAD_SIZE_MB,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
