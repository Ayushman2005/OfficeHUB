"""File management tools and secure temporary expiring file sharing router."""

from __future__ import annotations

import uuid
from datetime import timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Actor, get_optional_actor
from app.api.v1.jobs import ACTIVE_INLINE_BLOCKED_MIMES, serialize_job
from app.core.database import get_db, utcnow
from app.core.exceptions import AuthenticationError, NotFoundError, ValidationError
from app.core.rate_limit import limiter
from app.core.security import generate_opaque_token, hash_password, hash_token, verify_password
from app.engines import files_engine
from app.models.files import SharedLink, UploadedFile
from app.schemas.jobs import ProcessingJobOut
from app.services.job_service import JobCoordinator
from app.services.storage_service import StorageService

router = APIRouter(prefix="/files", tags=["File Management Tools"])


class FileToolRequest(BaseModel):
    file_ids: list[uuid.UUID] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    background: bool = False


class CreateShareRequest(BaseModel):
    file_id: uuid.UUID
    expires_minutes: int = Field(default=60, ge=5, le=1440)
    max_downloads: int = Field(default=5, ge=1, le=100)
    password: str = Field(default="", max_length=128)


class ShareDownloadRequest(BaseModel):
    password: str = Field(default="", max_length=128)


FILE_PROCESSORS = {
    "zip-create": files_engine.create_zip,
    "zip-extract": files_engine.extract_zip,
    "file-inspector": files_engine.inspect_files,
    "bulk-rename": files_engine.bulk_rename_files,
    "duplicate-detector": files_engine.detect_duplicate_files,
    "text-merge": files_engine.merge_text_files,
}


@router.post("/share")
async def create_temp_share_link(
    payload: CreateShareRequest,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    storage = StorageService()
    rec = await storage.get_owned_file(
        db, payload.file_id, user_id=actor.user_id, guest_session_id=actor.guest_session_id
    )
    raw_token = generate_opaque_token(24)
    expires_at = min(
        rec.expires_at if rec.expires_at.tzinfo else rec.expires_at.replace(tzinfo=timezone.utc),
        utcnow() + timedelta(minutes=payload.expires_minutes),
    )
    link = SharedLink(
        file_id=rec.id,
        user_id=actor.user_id,
        token_hash=hash_token(raw_token),
        password_hash=hash_password(payload.password) if payload.password else None,
        max_downloads=payload.max_downloads,
        expires_at=expires_at,
    )
    db.add(link)
    await db.commit()
    return {
        "share_token": raw_token,
        "share_path": f"/api/v1/files/share/{raw_token}",
        "filename": rec.original_filename,
        "size_bytes": rec.size_bytes,
        "password_protected": bool(payload.password),
        "max_downloads": payload.max_downloads,
        "expires_at": expires_at.isoformat(),
    }


@router.get("/share/{share_token}")
async def inspect_share_link(share_token: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    link = (
        await db.execute(select(SharedLink).where(SharedLink.token_hash == hash_token(share_token)))
    ).scalar_one_or_none()
    if not link:
        raise NotFoundError("Shared link not found.")
    exp = link.expires_at if link.expires_at.tzinfo else link.expires_at.replace(tzinfo=timezone.utc)
    if exp <= utcnow() or link.download_count >= link.max_downloads:
        raise NotFoundError("Shared link has expired or reached its download limit.")
    rec = (
        await db.execute(select(UploadedFile).where(UploadedFile.id == link.file_id, UploadedFile.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if not rec:
        raise NotFoundError("Shared file is no longer available.")
    file_exp = rec.expires_at if rec.expires_at.tzinfo else rec.expires_at.replace(tzinfo=timezone.utc)
    if file_exp <= utcnow():
        raise NotFoundError("Shared file has expired.")
    return {
        "filename": rec.original_filename,
        "size_bytes": rec.size_bytes,
        "password_protected": bool(link.password_hash),
        "remaining_downloads": link.max_downloads - link.download_count,
        "expires_at": exp.isoformat(),
    }


@router.post("/share/{share_token}/download")
@limiter.limit("15/minute")
async def download_shared_file(
    request: Request,
    share_token: str,
    payload: ShareDownloadRequest,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    now = utcnow()
    link = (
        await db.execute(select(SharedLink).where(SharedLink.token_hash == hash_token(share_token)))
    ).scalar_one_or_none()
    if not link:
        raise NotFoundError("Shared link not found.")
    exp = link.expires_at if link.expires_at.tzinfo else link.expires_at.replace(tzinfo=timezone.utc)
    if exp <= now or link.download_count >= link.max_downloads:
        raise NotFoundError("Shared link has expired or reached its download limit.")
    if link.password_hash and not verify_password(payload.password, link.password_hash):
        raise AuthenticationError("Incorrect password for shared link.")

    rec = (
        await db.execute(select(UploadedFile).where(UploadedFile.id == link.file_id, UploadedFile.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if not rec:
        raise NotFoundError("Shared file is no longer available.")
    file_exp = rec.expires_at if rec.expires_at.tzinfo else rec.expires_at.replace(tzinfo=timezone.utc)
    if file_exp <= now:
        raise NotFoundError("Shared file has expired.")
    path = StorageService().resolve_path(rec.stored_path)
    if not path.exists():
        raise NotFoundError("Shared file artifact missing.")

    update_res = await db.execute(
        update(SharedLink)
        .where(
            SharedLink.id == link.id,
            SharedLink.download_count < SharedLink.max_downloads,
        )
        .values(download_count=SharedLink.download_count + 1)
    )
    if update_res.rowcount != 1:
        await db.rollback()
        raise NotFoundError("Shared link has expired or reached its download limit.")
    await db.commit()
    media_type = "application/octet-stream" if rec.mime_type.lower() in ACTIVE_INLINE_BLOCKED_MIMES else rec.mime_type
    return FileResponse(
        path=str(path),
        media_type=media_type,
        filename=rec.original_filename,
        headers={
            "Content-Disposition": f'attachment; filename="{rec.original_filename}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
        },
    )


@router.post("/run/{tool_slug}", response_model=ProcessingJobOut)
async def run_file_tool(
    tool_slug: str,
    payload: FileToolRequest,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> ProcessingJobOut:
    processor = FILE_PROCESSORS.get(tool_slug)
    if not processor:
        raise NotFoundError(f"File management tool '{tool_slug}' does not exist.")

    coordinator = JobCoordinator()
    await coordinator.ensure_tool_allowed(db, tool_slug, is_guest=not actor.is_authenticated)

    storage = StorageService()
    input_files: list[UploadedFile] = []
    for fid in payload.file_ids:
        input_files.append(
            await storage.get_owned_file(
                db, fid, user_id=actor.user_id, guest_session_id=actor.guest_session_id
            )
        )

    if not input_files:
        raise ValidationError("Please upload at least one file.")

    job = await coordinator.create_job(
        db,
        tool_slug=tool_slug,
        category="files",
        input_files=input_files,
        parameters=payload.parameters,
        user_id=actor.user_id,
        guest_session_id=actor.guest_session_id,
    )
    await coordinator.run_sync_or_async(
        db, job=job, processor=processor, input_files=input_files, background=payload.background
    )
    return await serialize_job(db, job)
