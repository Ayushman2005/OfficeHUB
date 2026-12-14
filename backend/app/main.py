"""OfficeHub FastAPI application factory and lifespan manager."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

import app.models  # noqa: F401 - ensure all ORM tables are registered
from app.api.v1 import (
    admin,
    ai,
    auth,
    document,
    files,
    google,
    image,
    jobs,
    media,
    pdf,
    productivity,
    spreadsheet,
    system,
    users,
    workflows,
)
from app.core.config import get_settings
from app.core.database import Base, dispose_engine, get_session_factory, init_engine
from app.core.exceptions import _error_body, register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.rate_limit import limiter
from app.core.security import SecurityHeadersMiddleware
from app.services.auth_service import AuthService
from app.services.storage_service import StorageService
from app.services.tool_catalog import seed_tool_configs

logger = get_logger("officehub.app")


async def _reaper_loop(stop_event: asyncio.Event) -> None:
    """Periodic background cleanup loop deleting expired files every 5 minutes."""
    settings = get_settings()
    storage = StorageService(settings)
    factory = get_session_factory()
    while not stop_event.is_set():
        try:
            async with factory() as db:
                await storage.cleanup_expired(db)
        except Exception:
            logger.exception("Error in TTL file reaper loop")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=300)
        except TimeoutError:
            continue


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    configure_logging(
        debug=settings.DEBUG,
        log_level=settings.LOG_LEVEL,
        log_dir=settings.LOG_DIR,
        log_to_file=settings.LOG_TO_FILE,
    )
    engine = init_engine(settings)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = get_session_factory()
    async with factory() as db:
        await seed_tool_configs(db)
        await AuthService(settings).bootstrap_admin(db)

    stop_event = asyncio.Event()
    reaper_task = asyncio.create_task(_reaper_loop(stop_event))
    logger.info("OfficeHub API started", extra={"extra_data": {"env": settings.APP_ENV}})

    try:
        yield
    finally:
        stop_event.set()
        reaper_task.cancel()
        try:
            await reaper_task
        except asyncio.CancelledError:
            pass
        await dispose_engine()


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    settings = get_settings()
    app = FastAPI(
        title="OfficeHub API",
        version="1.0.0",
        description="Unified productivity, document, image, media, and optional AI processing API.",
        lifespan=lifespan,
    )

    app.state.limiter = limiter

    async def _rate_limit_handler(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            content=_error_body("RATE_LIMIT_EXCEEDED", "Too many requests. Please slow down and try again.", {}),
        )

    app.add_exception_handler(RateLimitExceeded, _rate_limit_handler)
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Guest-Session", "X-Google-Access-Token", "X-Requested-With"],
        expose_headers=["Content-Disposition"],
    )

    register_exception_handlers(app)

    api_prefix = "/api/v1"
    app.include_router(system.router, prefix=api_prefix)
    app.include_router(auth.router, prefix=api_prefix)
    app.include_router(users.router, prefix=api_prefix)
    app.include_router(jobs.router, prefix=api_prefix)
    app.include_router(pdf.router, prefix=api_prefix)
    app.include_router(image.router, prefix=api_prefix)
    app.include_router(document.router, prefix=api_prefix)
    app.include_router(spreadsheet.router, prefix=api_prefix)
    app.include_router(files.router, prefix=api_prefix)
    app.include_router(media.router, prefix=api_prefix)
    app.include_router(productivity.router, prefix=api_prefix)
    app.include_router(workflows.router, prefix=api_prefix)
    app.include_router(admin.router, prefix=api_prefix)
    app.include_router(ai.router, prefix=api_prefix)
    app.include_router(google.router, prefix=api_prefix)

    @app.get("/")
    async def root() -> dict[str, str]:
        return {"service": settings.APP_NAME, "docs": "/docs", "health": f"{api_prefix}/system/health"}

    return app


app = create_app()
