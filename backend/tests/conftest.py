"""Pytest fixtures for isolated async FastAPI and temporary storage testing."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient


@pytest_asyncio.fixture()
async def test_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Configure an isolated temporary SQLite DB and storage dir per test module/case."""
    db_path = tmp_path / "test_officehub.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_path.as_posix()}")
    monkeypatch.setenv("LOCAL_STORAGE_PATH", storage_dir.as_posix())
    monkeypatch.setenv("FILE_RETENTION_MINUTES", "60")
    monkeypatch.setenv("MAX_UPLOAD_SIZE_MB", "5")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_EMAIL", "admin@test.dev")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "AdminTest123!")
    # Isolate tests from external credentials stored in local .env
    for external_key in (
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "OPENAI_API_KEY",
        "FIREBASE_PROJECT_ID",
        "FIREBASE_API_KEY",
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "SMTP_HOST",
        "EMAILJS_SERVICE_ID",
        "EMAILJS_TEMPLATE_ID",
        "EMAILJS_PUBLIC_KEY",
        "EMAILJS_PRIVATE_KEY",
    ):
        monkeypatch.setenv(external_key, "")

    from app.core.config import get_settings
    from app.core.database import Base, dispose_engine, get_session_factory, init_engine
    from app.core.rate_limit import limiter
    from app.services.auth_service import AuthService
    from app.services.tool_catalog import seed_tool_configs

    get_settings.cache_clear()
    limiter.reset()
    await dispose_engine()

    settings = get_settings()
    engine = init_engine(settings)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = get_session_factory()
    async with factory() as db:
        await seed_tool_configs(db)
        await AuthService(settings).bootstrap_admin(db)

    from app.main import create_app

    app = create_app()
    yield app

    await dispose_engine()
    get_settings.cache_clear()


@pytest_asyncio.fixture()
async def client(test_app) -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
