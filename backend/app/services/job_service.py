"""Unified asynchronous processing job coordinator, WebSocket progress hub, and ZIP bundler."""

from __future__ import annotations

import asyncio
import io
import time
import uuid
import zipfile
from collections import defaultdict
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import WebSocket
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_session_factory, utcnow
from app.core.exceptions import (
    AuthorizationError,
    FileTooLargeError,
    NotFoundError,
    OfficeHubError,
    UnsupportedFormatError,
    ValidationError,
)
from app.core.logging import get_logger
from app.models.admin import AuditLog
from app.models.files import ProcessingHistory, ProcessingJob, ToolConfig, UploadedFile
from app.services.storage_service import StorageService
from app.services.tool_catalog import TOOL_BY_SLUG

logger = get_logger("officehub.jobs")


class JobProgressHub:
    """In-process async WebSocket connection registry keyed by job_id."""

    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def subscribe(self, job_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[job_id].add(websocket)

    async def unsubscribe(self, job_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            conns = self._connections.get(job_id)
            if conns:
                conns.discard(websocket)
                if not conns:
                    del self._connections[job_id]

    async def broadcast(self, job_id: str, payload: dict[str, Any]) -> None:
        async with self._lock:
            targets = list(self._connections.get(job_id, set()))
        dead: list[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        if dead:
            async with self._lock:
                for ws in dead:
                    self._connections.get(job_id, set()).discard(ws)


progress_hub = JobProgressHub()


class JobCancelledError(OfficeHubError):
    status_code = 499
    code = "JOB_CANCELLED"


class JobCoordinator:
    """Coordinates job creation, execution, progress streaming, cancellation, and ZIP downloads."""

    _active_tasks: dict[str, asyncio.Task[Any]] = {}
    _cancel_flags: set[str] = set()

    def __init__(self, storage: StorageService | None = None) -> None:
        self.settings = get_settings()
        self.storage = storage or StorageService(self.settings)

    @classmethod
    def is_cancelled(cls, job_id: str) -> bool:
        return job_id in cls._cancel_flags

    @classmethod
    async def request_cancel(cls, db: AsyncSession, job: ProcessingJob) -> ProcessingJob:
        if job.status in {"completed", "failed", "cancelled", "expired"}:
            return job
        cls._cancel_flags.add(str(job.id))
        job.status = "cancelled"
        job.stage_message = "Cancelled by user"
        await db.commit()
        task = cls._active_tasks.get(str(job.id))
        if task and not task.done():
            task.cancel()
        await progress_hub.broadcast(
            str(job.id),
            {"job_id": str(job.id), "status": "cancelled", "progress": job.progress, "stage_message": job.stage_message},
        )
        return job

    async def ensure_tool_allowed(
        self,
        db: AsyncSession,
        tool_slug: str,
        *,
        is_guest: bool,
    ) -> ToolConfig | None:
        cfg = (await db.execute(select(ToolConfig).where(ToolConfig.tool_slug == tool_slug))).scalar_one_or_none()
        if cfg is not None:
            if not cfg.is_enabled:
                raise AuthorizationError(f"Tool '{cfg.display_name}' is currently disabled by an administrator.")
            if is_guest and not cfg.guest_allowed:
                raise AuthorizationError(f"Please sign in to access '{cfg.display_name}'.")
        return cfg

    @staticmethod
    def validate_tool_inputs(
        tool_slug: str,
        input_files: list[UploadedFile],
        cfg: ToolConfig | None = None,
    ) -> None:
        """Enforce accepted extensions and configured max file size per tool."""
        tool_def = TOOL_BY_SLUG.get(tool_slug)
        allowed_exts = set(tool_def.accepted_extensions) if tool_def and tool_def.accepted_extensions else None
        max_bytes = (cfg.max_file_size_mb * 1024 * 1024) if cfg and cfg.max_file_size_mb else None

        for rec in input_files:
            ext = Path(rec.original_filename).suffix.lower()
            if allowed_exts is not None and ext not in allowed_exts:
                raise UnsupportedFormatError(
                    f"File extension '{ext or 'none'}' is not supported for '{tool_slug}'.",
                    details={"allowed_extensions": sorted(allowed_exts)},
                )
            if max_bytes is not None and rec.size_bytes > max_bytes:
                raise FileTooLargeError(
                    f"File '{rec.original_filename}' exceeds the {cfg.max_file_size_mb} MB limit for this tool."  # type: ignore[union-attr]
                )

    async def create_job(
        self,
        db: AsyncSession,
        *,
        tool_slug: str,
        category: str,
        input_files: list[UploadedFile],
        parameters: dict[str, Any],
        user_id: uuid.UUID | None = None,
        guest_session_id: str | None = None,
        engine_used: str = "default",
    ) -> ProcessingJob:
        cfg = (await db.execute(select(ToolConfig).where(ToolConfig.tool_slug == tool_slug))).scalar_one_or_none()
        if input_files:
            self.validate_tool_inputs(tool_slug, input_files, cfg)
        expires_at = utcnow() + timedelta(minutes=self.settings.FILE_RETENTION_MINUTES)
        job = ProcessingJob(
            user_id=user_id,
            guest_session_id=guest_session_id,
            tool_slug=tool_slug,
            category=category,
            status="queued",
            progress=0,
            stage_message="Queued for processing",
            input_file_ids=[str(f.id) for f in input_files],
            output_file_ids=[],
            parameters=parameters,
            engine_used=engine_used,
            expires_at=expires_at,
        )
        db.add(job)
        await db.flush()
        await db.commit()
        await db.refresh(job)
        return job

    async def run_sync_or_async(
        self,
        db: AsyncSession,
        *,
        job: ProcessingJob,
        processor: Callable[[list[Path], dict[str, Any], Callable[[int, str], None]], dict[str, Any]],
        input_files: list[UploadedFile],
        background: bool = False,
    ) -> ProcessingJob:
        """Execute a pure processing engine function either inline or in background task."""
        if background:
            task = asyncio.create_task(self._execute_job(str(job.id), processor))
            self._active_tasks[str(job.id)] = task
            return job
        await self._execute_job_with_session(db, job, input_files, processor)
        await db.refresh(job)
        return job

    async def _execute_job(
        self,
        job_id: str,
        processor: Callable[[list[Path], dict[str, Any], Callable[[int, str], None]], dict[str, Any]],
    ) -> None:
        try:
            factory = get_session_factory()
            async with factory() as db:
                job = (
                    await db.execute(select(ProcessingJob).where(ProcessingJob.id == uuid.UUID(job_id)))
                ).scalar_one_or_none()
                if not job:
                    return
                parsed_ids = [uuid.UUID(fid) for fid in job.input_file_ids]
                input_files: list[UploadedFile] = []
                if parsed_ids:
                    rows = (await db.execute(select(UploadedFile).where(UploadedFile.id.in_(parsed_ids)))).scalars().all()
                    by_id = {r.id: r for r in rows}
                    input_files = [by_id[uid] for uid in parsed_ids if uid in by_id]
                await self._execute_job_with_session(db, job, input_files, processor)
        finally:
            self._active_tasks.pop(job_id, None)

    async def _execute_job_with_session(
        self,
        db: AsyncSession,
        job: ProcessingJob,
        input_files: list[UploadedFile],
        processor: Callable[[list[Path], dict[str, Any], Callable[[int, str], None]], dict[str, Any]],
    ) -> None:
        job_id_str = str(job.id)
        started = time.perf_counter()
        loop = asyncio.get_running_loop()
        input_paths = [self.storage.resolve_path(f.stored_path) for f in input_files]
        original_bytes = sum(f.size_bytes for f in input_files)

        job.status = "processing"
        job.progress = 10
        job.stage_message = "Initializing engine"
        await db.commit()
        await progress_hub.broadcast(job_id_str, {"job_id": job_id_str, "status": "processing", "progress": 10, "stage_message": job.stage_message})

        def report_progress(pct: int, msg: str) -> None:
            if self.is_cancelled(job_id_str):
                raise JobCancelledError("Job cancelled during execution.")
            clamped = max(0, min(99, pct))
            try:
                if not loop.is_closed():
                    asyncio.run_coroutine_threadsafe(
                        progress_hub.broadcast(
                            job_id_str,
                            {"job_id": job_id_str, "status": "processing", "progress": clamped, "stage_message": msg},
                        ),
                        loop,
                    )
            except Exception:
                pass

        try:
            result = await asyncio.wait_for(
                asyncio.to_thread(processor, input_paths, dict(job.parameters), report_progress),
                timeout=self.settings.PROCESSING_TIMEOUT_SECONDS,
            )

            if self.is_cancelled(job_id_str):
                raise JobCancelledError("Job cancelled before completion.")

            outputs_meta = result.get("outputs", [])
            output_ids: list[str] = []
            processed_bytes = 0
            output_names: list[str] = []

            for out in outputs_meta:
                saved = await self.storage.save_bytes(
                    db,
                    data=out["data"],
                    filename=out["filename"],
                    mime_type=out["mime_type"],
                    user_id=job.user_id,
                    guest_session_id=job.guest_session_id,
                    is_output=True,
                )
                output_ids.append(str(saved.id))
                processed_bytes += saved.size_bytes
                output_names.append(saved.original_filename)

            elapsed_ms = int((time.perf_counter() - started) * 1000)
            job.status = "completed"
            job.progress = 100
            job.stage_message = "Completed"
            job.output_file_ids = output_ids
            job.result_metadata = {
                **result.get("metadata", {}),
                "original_bytes": original_bytes,
                "processed_bytes": processed_bytes,
            }
            if result.get("engine_used"):
                job.engine_used = str(result["engine_used"])
            job.duration_ms = elapsed_ms

            db.add(
                ProcessingHistory(
                    user_id=job.user_id,
                    job_id=job.id,
                    tool_slug=job.tool_slug,
                    category=job.category,
                    input_summary=f"{len(input_files)} file(s)" if input_files else "Generated input",
                    output_summary=", ".join(output_names[:3]) or "Metadata result",
                    original_bytes=original_bytes,
                    processed_bytes=processed_bytes,
                    status="completed",
                )
            )
            db.add(
                AuditLog(
                    actor_user_id=job.user_id,
                    event_type="job.completed",
                    target_type="processing_job",
                    target_id=job_id_str,
                    metadata_json={"tool_slug": job.tool_slug, "duration_ms": elapsed_ms, "outputs": len(output_ids)},
                )
            )
            await db.commit()
            await progress_hub.broadcast(
                job_id_str,
                {
                    "job_id": job_id_str,
                    "status": "completed",
                    "progress": 100,
                    "stage_message": "Completed",
                    "output_file_ids": output_ids,
                    "result_metadata": job.result_metadata,
                },
            )
        except (asyncio.CancelledError, JobCancelledError):
            await db.rollback()
            job.status = "cancelled"
            job.stage_message = "Cancelled"
            await db.commit()
            await progress_hub.broadcast(
                job_id_str,
                {"job_id": job_id_str, "status": "cancelled", "progress": job.progress, "stage_message": "Cancelled"},
            )
        except TimeoutError:
            await db.rollback()
            job.status = "failed"
            job.error_code = "PROCESSING_TIMEOUT"
            job.error_message = f"Processing exceeded timeout of {self.settings.PROCESSING_TIMEOUT_SECONDS}s."
            job.stage_message = "Timed out"
            await db.commit()
            await progress_hub.broadcast(job_id_str, {"job_id": job_id_str, "status": "failed", "error_code": job.error_code, "error_message": job.error_message})
        except OfficeHubError as exc:
            await db.rollback()
            job.status = "failed"
            job.error_code = exc.code
            job.error_message = exc.message
            job.stage_message = "Failed"
            await db.commit()
            await progress_hub.broadcast(job_id_str, {"job_id": job_id_str, "status": "failed", "error_code": exc.code, "error_message": exc.message})
        except Exception:
            await db.rollback()
            logger.exception("Processing job failed unexpectedly", extra={"extra_data": {"job_id": job_id_str, "tool_slug": job.tool_slug}})
            job.status = "failed"
            job.error_code = "PROCESSING_FAILED"
            job.error_message = "Processing failed due to an unexpected error."
            job.stage_message = "Failed"
            await db.commit()
            await progress_hub.broadcast(job_id_str, {"job_id": job_id_str, "status": "failed", "error_code": job.error_code, "error_message": job.error_message})
        finally:
            self._cancel_flags.discard(job_id_str)

    async def get_owned_job(
        self,
        db: AsyncSession,
        job_id: uuid.UUID,
        *,
        user_id: uuid.UUID | None = None,
        guest_session_id: str | None = None,
    ) -> ProcessingJob:
        job = (await db.execute(select(ProcessingJob).where(ProcessingJob.id == job_id))).scalar_one_or_none()
        if not job:
            raise NotFoundError("Processing job not found.")
        if job.user_id is not None:
            if user_id != job.user_id:
                raise AuthorizationError("You do not have permission to view this job.")
        elif job.guest_session_id is not None:
            if guest_session_id != job.guest_session_id:
                raise AuthorizationError("Guest session mismatch for this job.")
        else:
            raise AuthorizationError("You do not have permission to view this job.")
        return job

    async def bundle_outputs_as_zip(
        self,
        db: AsyncSession,
        job: ProcessingJob,
        *,
        user_id: uuid.UUID | None = None,
        guest_session_id: str | None = None,
    ) -> bytes:
        if not job.output_file_ids:
            raise ValidationError("This job has no downloadable output files.")
        resolved_items: list[tuple[Path, str]] = []
        for fid_str in job.output_file_ids:
            file_rec = await self.storage.get_owned_file(
                db,
                uuid.UUID(fid_str),
                user_id=user_id,
                guest_session_id=guest_session_id,
            )
            resolved_items.append((self.storage.resolve_path(file_rec.stored_path), file_rec.original_filename))

        def _build_zip() -> bytes:
            buf = io.BytesIO()
            seen_names: set[str] = set()
            with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for abs_path, orig_name in resolved_items:
                    name = orig_name
                    if name in seen_names:
                        stem = Path(name).stem
                        ext = Path(name).suffix
                        idx = 2
                        while f"{stem}_{idx}{ext}" in seen_names:
                            idx += 1
                        name = f"{stem}_{idx}{ext}"
                    seen_names.add(name)
                    zf.write(abs_path, arcname=name)
            return buf.getvalue()

        return await asyncio.to_thread(_build_zip)
