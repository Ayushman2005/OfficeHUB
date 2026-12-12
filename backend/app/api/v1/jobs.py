"""File upload, job status, download, ZIP bundle, cancellation, and WebSocket endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Actor, get_optional_actor, resolve_ws_actor
from app.core.config import get_settings
from app.core.database import get_db, get_session_factory
from app.core.exceptions import OfficeHubError, ValidationError
from app.models.files import ProcessingJob, UploadedFile
from app.schemas.jobs import ProcessingJobOut, UploadedFileOut
from app.services.job_service import JobCoordinator, progress_hub
from app.services.storage_service import StorageService

router = APIRouter(prefix="/jobs", tags=["Jobs & Files"])

ACTIVE_INLINE_BLOCKED_MIMES = {
    "text/html",
    "application/xhtml+xml",
    "image/svg+xml",
    "application/xml",
    "text/xml",
    "application/javascript",
    "text/javascript",
}


async def serialize_job(
    db: AsyncSession,
    job: ProcessingJob,
    *,
    files_by_id: dict[uuid.UUID, UploadedFile] | None = None,
) -> ProcessingJobOut:
    output_files: list[UploadedFileOut] = []
    parsed_ids: list[uuid.UUID] = []
    for fid in job.output_file_ids:
        try:
            parsed_ids.append(uuid.UUID(fid))
        except ValueError:
            continue

    if parsed_ids:
        if files_by_id is None:
            rows = (
                await db.execute(
                    select(UploadedFile).where(UploadedFile.id.in_(parsed_ids), UploadedFile.deleted_at.is_(None))
                )
            ).scalars().all()
            files_by_id = {r.id: r for r in rows}
        for uid in parsed_ids:
            rec = files_by_id.get(uid)
            if rec:
                output_files.append(UploadedFileOut.model_validate(rec))

    return ProcessingJobOut(
        id=job.id,
        tool_slug=job.tool_slug,
        category=job.category,
        status=job.status,
        progress=job.progress,
        stage_message=job.stage_message,
        input_file_ids=job.input_file_ids,
        output_file_ids=job.output_file_ids,
        output_files=output_files,
        result_metadata=job.result_metadata,
        engine_used=job.engine_used,
        error_code=job.error_code,
        error_message=job.error_message,
        duration_ms=job.duration_ms,
        expires_at=job.expires_at,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


@router.post("/upload", response_model=list[UploadedFileOut])
async def upload_files(
    files: list[UploadFile] = File(...),
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> list[UploadedFileOut]:
    storage = StorageService()
    if len(files) > storage.settings.MAX_BATCH_FILES:
        raise ValidationError(f"Maximum {storage.settings.MAX_BATCH_FILES} files allowed per batch.")
    saved: list[UploadedFileOut] = []
    for f in files:
        rec = await storage.save_upload(
            db,
            f,
            user_id=actor.user_id,
            guest_session_id=actor.guest_session_id,
        )
        saved.append(UploadedFileOut.model_validate(rec))
    await db.commit()
    return saved


@router.get("/", response_model=list[ProcessingJobOut])
async def list_jobs(
    limit: int = Query(default=20, ge=1, le=100),
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> list[ProcessingJobOut]:
    if actor.user_id:
        stmt = select(ProcessingJob).where(ProcessingJob.user_id == actor.user_id)
    elif actor.guest_session_id:
        stmt = select(ProcessingJob).where(ProcessingJob.guest_session_id == actor.guest_session_id)
    else:
        return []
    rows = (await db.execute(stmt.order_by(ProcessingJob.created_at.desc()).limit(limit))).scalars().all()
    all_output_ids: set[uuid.UUID] = set()
    for job in rows:
        for fid in job.output_file_ids:
            try:
                all_output_ids.add(uuid.UUID(fid))
            except ValueError:
                continue
    files_by_id: dict[uuid.UUID, UploadedFile] = {}
    if all_output_ids:
        file_rows = (
            await db.execute(
                select(UploadedFile).where(UploadedFile.id.in_(all_output_ids), UploadedFile.deleted_at.is_(None))
            )
        ).scalars().all()
        files_by_id = {r.id: r for r in file_rows}
    return [await serialize_job(db, j, files_by_id=files_by_id) for j in rows]


@router.get("/{job_id}", response_model=ProcessingJobOut)
async def get_job(
    job_id: uuid.UUID,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> ProcessingJobOut:
    job = await JobCoordinator().get_owned_job(
        db, job_id, user_id=actor.user_id, guest_session_id=actor.guest_session_id
    )
    return await serialize_job(db, job)


@router.post("/{job_id}/cancel", response_model=ProcessingJobOut)
async def cancel_job(
    job_id: uuid.UUID,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> ProcessingJobOut:
    coordinator = JobCoordinator()
    job = await coordinator.get_owned_job(
        db, job_id, user_id=actor.user_id, guest_session_id=actor.guest_session_id
    )
    updated = await coordinator.request_cancel(db, job)
    return await serialize_job(db, updated)


@router.get("/files/{file_id}/download")
async def download_file(
    file_id: uuid.UUID,
    inline: bool = Query(default=False),
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    storage = StorageService()
    rec = await storage.get_owned_file(
        db, file_id, user_id=actor.user_id, guest_session_id=actor.guest_session_id
    )
    path = storage.resolve_path(rec.stored_path)
    force_attachment = rec.mime_type.lower() in ACTIVE_INLINE_BLOCKED_MIMES
    disposition = "inline" if (inline and not force_attachment) else "attachment"
    headers = {
        "Content-Disposition": f'{disposition}; filename="{rec.original_filename}"',
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox; default-src 'none'",
        "Cache-Control": "private, no-store",
    }
    return FileResponse(
        path=str(path),
        media_type=rec.mime_type,
        filename=rec.original_filename,
        headers=headers,
    )


@router.get("/{job_id}/download-zip")
async def download_job_zip(
    job_id: uuid.UUID,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> Response:
    coordinator = JobCoordinator()
    job = await coordinator.get_owned_job(
        db, job_id, user_id=actor.user_id, guest_session_id=actor.guest_session_id
    )
    zip_bytes = await coordinator.bundle_outputs_as_zip(
        db, job, user_id=actor.user_id, guest_session_id=actor.guest_session_id
    )
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="officehub_{job.tool_slug}_{str(job.id)[:8]}.zip"'},
    )


@router.websocket("/ws/{job_id}")
async def job_progress_ws(websocket: WebSocket, job_id: str) -> None:
    try:
        parsed_job_id = uuid.UUID(job_id)
    except ValueError:
        await websocket.close(code=1008)
        return

    settings = get_settings()
    factory = get_session_factory()
    async with factory() as db:
        actor = await resolve_ws_actor(websocket, db, settings)
        if actor is None:
            await websocket.close(code=1008)
            return
        try:
            owned_job = await JobCoordinator().get_owned_job(
                db,
                parsed_job_id,
                user_id=actor.user_id,
                guest_session_id=actor.guest_session_id,
            )
            snapshot = {
                "job_id": job_id,
                "status": owned_job.status,
                "progress": owned_job.progress,
                "stage_message": owned_job.stage_message,
                "error_message": owned_job.error_message,
            }
        except OfficeHubError:
            await websocket.close(code=1008)
            return

    await progress_hub.subscribe(job_id, websocket)
    try:
        await websocket.send_json(snapshot)
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await progress_hub.unsubscribe(job_id, websocket)
    except Exception:
        await progress_hub.unsubscribe(job_id, websocket)
