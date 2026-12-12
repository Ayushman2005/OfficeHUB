"""Celery worker configuration and scheduled retention cleanup task."""

from __future__ import annotations

import asyncio

from celery import Celery

from app.core.config import get_settings
from app.core.database import dispose_engine, get_session_factory, init_engine
from app.services.storage_service import StorageService

settings = get_settings()

celery_app = Celery(
    "officehub",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_time_limit=settings.PROCESSING_TIMEOUT_SECONDS + 30,
    task_soft_time_limit=settings.PROCESSING_TIMEOUT_SECONDS,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "reap-expired-files-every-5m": {
            "task": "officehub.reap_expired_files",
            "schedule": 300.0,
        }
    },
)


@celery_app.task(name="officehub.reap_expired_files")
def reap_expired_files_task() -> int:
    """Periodic Celery Beat task removing expired uploads and outputs."""

    async def _run() -> int:
        init_engine(settings)
        try:
            factory = get_session_factory()
            async with factory() as db:
                return await StorageService(settings).cleanup_expired(db)
        finally:
            await dispose_engine()

    return asyncio.run(_run())
