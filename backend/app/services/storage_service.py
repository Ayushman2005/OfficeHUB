"""Storage abstraction (Local sandboxed storage + optional S3) and 60-minute TTL retention reaper."""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta, timezone
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import utcnow
from app.core.exceptions import AuthorizationError, FileTooLargeError, NotFoundError
from app.core.logging import get_logger
from app.models.ai import DocumentChunk
from app.models.files import ProcessingJob, UploadedFile
from app.utils.file_security import (
    compute_sha256,
    safe_join,
    sanitize_filename,
    scan_bytes_with_clamav,
    validate_uploaded_bytes,
)

logger = get_logger("officehub.storage")


class StorageService:
    """Manages secure sandboxed file writes, reads, ownership checks, and TTL expiry."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.root = self.settings.storage_root

    def _owner_folder(self, user_id: uuid.UUID | None, guest_session_id: str | None) -> str:
        if user_id:
            return f"users/{user_id}"
        if guest_session_id:
            safe_guest = "".join(c for c in guest_session_id if c.isalnum() or c in "-_")[:48]
            return f"guests/{safe_guest or 'anon'}"
        return "guests/anon"

    def resolve_path(self, stored_path: str) -> Path:
        """Resolve a stored relative path safely inside storage_root."""
        return safe_join(self.root, stored_path)

    async def save_upload(
        self,
        db: AsyncSession,
        upload: UploadFile,
        *,
        user_id: uuid.UUID | None = None,
        guest_session_id: str | None = None,
        allowed_extensions: set[str] | None = None,
        max_bytes: int | None = None,
        retention_minutes: int | None = None,
    ) -> UploadedFile:
        """Stream-read, validate, scan, store, and persist metadata for an uploaded file."""
        limit = max_bytes if max_bytes is not None else self.settings.max_upload_bytes
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise FileTooLargeError(
                    f"File exceeds maximum allowed limit of {round(limit / (1024 * 1024), 2)} MB."
                )
            chunks.append(chunk)
        data = b"".join(chunks)

        raw_name = upload.filename or "upload.bin"
        safe_name, detected_mime = validate_uploaded_bytes(
            data,
            raw_name,
            allowed_extensions=allowed_extensions,
            max_bytes=limit,
        )
        await asyncio.to_thread(scan_bytes_with_clamav, data, self.settings)

        return await self.save_bytes(
            db,
            data=data,
            filename=safe_name,
            mime_type=detected_mime,
            user_id=user_id,
            guest_session_id=guest_session_id,
            is_output=False,
            retention_minutes=retention_minutes,
        )

    async def save_bytes(
        self,
        db: AsyncSession,
        *,
        data: bytes,
        filename: str,
        mime_type: str,
        user_id: uuid.UUID | None = None,
        guest_session_id: str | None = None,
        is_output: bool = True,
        retention_minutes: int | None = None,
    ) -> UploadedFile:
        """Persist raw bytes to sandboxed storage and record UploadedFile row."""
        safe_name = sanitize_filename(filename)
        file_id = uuid.uuid4()
        folder = self._owner_folder(user_id, guest_session_id)
        ext = Path(safe_name).suffix.lower()
        rel_path = f"{folder}/{'outputs' if is_output else 'uploads'}/{file_id}{ext}"
        abs_path = self.resolve_path(rel_path)

        def _write_disk() -> None:
            abs_path.parent.mkdir(parents=True, exist_ok=True)
            abs_path.write_bytes(data)

        await asyncio.to_thread(_write_disk)

        ttl = retention_minutes or self.settings.FILE_RETENTION_MINUTES
        expires_at = utcnow() + timedelta(minutes=ttl)

        record = UploadedFile(
            id=file_id,
            user_id=user_id,
            guest_session_id=guest_session_id,
            original_filename=safe_name,
            stored_path=rel_path,
            mime_type=mime_type,
            sha256_checksum=compute_sha256(data),
            size_bytes=len(data),
            is_output=is_output,
            expires_at=expires_at,
        )
        db.add(record)
        await db.flush()
        return record

    async def get_owned_file(
        self,
        db: AsyncSession,
        file_id: uuid.UUID,
        *,
        user_id: uuid.UUID | None = None,
        guest_session_id: str | None = None,
    ) -> UploadedFile:
        """Fetch an active, non-expired UploadedFile and enforce strict owner isolation."""
        stmt = select(UploadedFile).where(UploadedFile.id == file_id, UploadedFile.deleted_at.is_(None))
        result = await db.execute(stmt)
        record = result.scalar_one_or_none()
        if record is None:
            raise NotFoundError("File not found or has expired.")

        expires = record.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires <= utcnow():
            raise NotFoundError("File has expired and is scheduled for deletion.")

        if record.user_id is not None:
            if user_id != record.user_id:
                raise AuthorizationError("You do not have permission to access this file.")
        elif record.guest_session_id is not None:
            if guest_session_id != record.guest_session_id:
                raise AuthorizationError("Guest session mismatch for this file.")
        else:
            raise AuthorizationError("You do not have permission to access this file.")

        abs_path = self.resolve_path(record.stored_path)
        if not abs_path.exists():
            raise NotFoundError("Stored file artifact is no longer available.")
        return record

    async def delete_file_artifact(self, db: AsyncSession, record: UploadedFile) -> None:
        """Delete physical file from disk, purge derived chunks, and mark metadata deleted."""
        try:
            abs_path = self.resolve_path(record.stored_path)
            if abs_path.exists():
                await asyncio.to_thread(abs_path.unlink, missing_ok=True)
        except Exception:
            logger.warning("Failed removing expired artifact path", extra={"extra_data": {"file_id": str(record.id)}})
        await db.execute(delete(DocumentChunk).where(DocumentChunk.file_id == record.id))
        record.deleted_at = utcnow()
        await db.flush()

    async def cleanup_expired(self, db: AsyncSession) -> int:
        """Reap expired uploaded files and mark expired processing jobs."""
        now = utcnow()
        stmt = select(UploadedFile).where(
            UploadedFile.deleted_at.is_(None),
            UploadedFile.expires_at <= now,
        )
        expired_files = (await db.execute(stmt)).scalars().all()
        count = 0
        for file_rec in expired_files:
            await self.delete_file_artifact(db, file_rec)
            count += 1

        job_stmt = select(ProcessingJob).where(
            ProcessingJob.status.in_(("queued", "processing", "completed", "failed", "cancelled")),
            ProcessingJob.expires_at <= now,
        )
        expired_jobs = (await db.execute(job_stmt)).scalars().all()
        for job in expired_jobs:
            job.status = "expired"

        await db.commit()
        if count:
            logger.info("Reaped expired temporary files", extra={"extra_data": {"deleted_count": count}})
        return count
