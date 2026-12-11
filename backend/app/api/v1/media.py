"""Audio and video processing tools API router (FFmpeg-backed)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Actor, get_optional_actor
from app.api.v1.jobs import serialize_job
from app.core.database import get_db
from app.core.exceptions import NotFoundError, ValidationError
from app.engines import media_engine
from app.models.files import UploadedFile
from app.schemas.jobs import ProcessingJobOut
from app.services.job_service import JobCoordinator
from app.services.storage_service import StorageService

router = APIRouter(prefix="/media", tags=["Audio & Video Tools"])


class MediaToolRequest(BaseModel):
    file_ids: list[uuid.UUID] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    background: bool = False


MEDIA_PROCESSORS = {
    "media-extract-audio": media_engine.extract_audio,
    "media-compress": media_engine.compress_media,
    "media-trim": media_engine.trim_media,
    "media-gif": media_engine.video_gif_convert,
    "media-audio-convert": media_engine.convert_audio,
    "media-thumbnail": media_engine.video_thumbnail,
    "media-remove-audio": media_engine.remove_audio,
    "media-resolution": media_engine.adjust_resolution,
}


@router.post("/run/{tool_slug}", response_model=ProcessingJobOut)
async def run_media_tool(
    tool_slug: str,
    payload: MediaToolRequest,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> ProcessingJobOut:
    processor = MEDIA_PROCESSORS.get(tool_slug)
    if not processor:
        raise NotFoundError(f"Media tool '{tool_slug}' does not exist.")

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
        raise ValidationError("Please upload an audio or video file.")

    job = await coordinator.create_job(
        db,
        tool_slug=tool_slug,
        category="media",
        input_files=input_files,
        parameters=payload.parameters,
        user_id=actor.user_id,
        guest_session_id=actor.guest_session_id,
    )
    await coordinator.run_sync_or_async(
        db, job=job, processor=processor, input_files=input_files, background=payload.background
    )
    return await serialize_job(db, job)
