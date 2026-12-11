"""Image tools API router dispatching conversion, editing, optimization, OCR, QR/barcode, and AI bg removal."""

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
from app.engines import image_engine
from app.models.files import UploadedFile
from app.schemas.jobs import ProcessingJobOut
from app.services.job_service import JobCoordinator
from app.services.storage_service import StorageService

router = APIRouter(prefix="/image", tags=["Image Tools"])


class ImageToolRequest(BaseModel):
    file_ids: list[uuid.UUID] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    background: bool = False


IMAGE_PROCESSORS = {
    "image-convert": image_engine.convert_images,
    "heic-to-jpg": lambda ins, params, cb: image_engine.convert_images(ins, {**params, "target_format": "jpg"}, cb),
    "svg-to-png": lambda ins, params, cb: image_engine.convert_images(ins, {**params, "target_format": "png"}, cb),
    "ico-generator": lambda ins, params, cb: image_engine.convert_images(ins, {**params, "target_format": "ico"}, cb),
    "image-crop": image_engine.crop_image,
    "image-resize": image_engine.resize_image,
    "image-rotate-flip": image_engine.rotate_flip_image,
    "image-adjust": image_engine.adjust_image,
    "image-watermark": image_engine.watermark_image,
    "image-rounded": image_engine.round_corners_image,
    "image-bg-remove": image_engine.remove_background,
    "image-compress": image_engine.compress_images,
    "image-exif": image_engine.inspect_and_strip_exif,
    "passport-photo": image_engine.passport_photo,
    "qr-generator": image_engine.generate_qr,
    "qr-scanner": image_engine.scan_qr,
    "barcode-generator": image_engine.generate_barcode,
    "image-ocr": image_engine.ocr_image,
    "color-palette": image_engine.extract_color_palette,
    "image-collage": image_engine.create_collage,
    "signature-bg-remover": image_engine.remove_signature_background,
    "image-enhance": image_engine.enhance_image_resolution,
}

NO_FILE_REQUIRED_SLUGS = {"qr-generator", "barcode-generator"}


@router.post("/run/{tool_slug}", response_model=ProcessingJobOut)
async def run_image_tool(
    tool_slug: str,
    payload: ImageToolRequest,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> ProcessingJobOut:
    processor = IMAGE_PROCESSORS.get(tool_slug)
    if not processor:
        raise NotFoundError(f"Image tool '{tool_slug}' does not exist.")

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

    if not input_files and tool_slug not in NO_FILE_REQUIRED_SLUGS:
        raise ValidationError("Please upload at least one image file.")

    job = await coordinator.create_job(
        db,
        tool_slug=tool_slug,
        category="image",
        input_files=input_files,
        parameters=payload.parameters,
        user_id=actor.user_id,
        guest_session_id=actor.guest_session_id,
    )
    await coordinator.run_sync_or_async(
        db, job=job, processor=processor, input_files=input_files, background=payload.background
    )
    return await serialize_job(db, job)
