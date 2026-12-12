"""PDF tools API router dispatching all 34 PDF organization, conversion, optimization, security, and advanced tools."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Actor, get_optional_actor
from app.api.v1.jobs import serialize_job
from app.core.database import get_db
from app.core.exceptions import NotFoundError, ValidationError
from app.engines import pdf_conv_adv, pdf_org
from app.models.files import UploadedFile
from app.schemas.jobs import ProcessingJobOut
from app.services.job_service import JobCoordinator
from app.services.storage_service import StorageService

router = APIRouter(prefix="/pdf", tags=["PDF Tools"])


class ToolExecutionRequest(BaseModel):
    file_ids: list[uuid.UUID] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    background: bool = False


PDF_PROCESSORS = {
    "pdf-merge": pdf_org.merge_pdfs,
    "pdf-split": pdf_org.split_pdf,
    "pdf-extract": pdf_org.extract_pages,
    "pdf-delete": pdf_org.delete_pages,
    "pdf-reorder": pdf_org.reorder_pages,
    "pdf-rotate": pdf_org.rotate_pages,
    "pdf-duplicate": pdf_org.duplicate_pages,
    "pdf-crop": pdf_org.crop_pdf,
    "pdf-compress": pdf_org.compress_pdf,
    "pdf-repair": pdf_org.repair_pdf,
    "pdf-protect": pdf_org.protect_pdf,
    "pdf-unlock": pdf_org.unlock_pdf,
    "pdf-watermark": pdf_org.watermark_pdf,
    "pdf-page-numbers": pdf_org.add_page_numbers,
    "pdf-redact": pdf_org.redact_pdf,
    "pdf-sign": pdf_org.sign_pdf,
    "pdf-metadata": pdf_org.edit_pdf_metadata,
    "pdf-to-word": pdf_conv_adv.pdf_to_word,
    "word-to-pdf": pdf_conv_adv.word_to_pdf,
    "pdf-to-ppt": pdf_conv_adv.pdf_to_ppt,
    "ppt-to-pdf": pdf_conv_adv.ppt_to_pdf,
    "excel-to-pdf": pdf_conv_adv.excel_to_pdf,
    "pdf-tables-to-excel": pdf_conv_adv.pdf_tables_to_excel,
    "jpg-to-pdf": pdf_conv_adv.images_to_pdf,
    "png-to-pdf": pdf_conv_adv.images_to_pdf,
    "pdf-to-jpg": lambda ins, params, cb: pdf_conv_adv.pdf_to_images(ins, params, cb, fmt="jpg"),
    "pdf-to-png": lambda ins, params, cb: pdf_conv_adv.pdf_to_images(ins, params, cb, fmt="png"),
    "html-to-pdf": pdf_conv_adv.html_to_pdf,
    "text-to-pdf": pdf_conv_adv.text_to_pdf,
    "pdf-to-text": pdf_conv_adv.pdf_to_text,
    "pdf-annotate": pdf_conv_adv.annotate_pdf,
    "pdf-ocr": pdf_conv_adv.ocr_pdf,
    "pdf-search": pdf_conv_adv.search_pdf,
    "pdf-compare": pdf_conv_adv.compare_pdfs,
    "pdf-extract-images": pdf_conv_adv.extract_pdf_images,
}

OPTIONAL_UPLOAD_SLUGS = {"html-to-pdf", "text-to-pdf"}


@router.get("/inspect/{file_id}")
async def inspect_pdf(
    file_id: uuid.UUID,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Return page count and PDF metadata for interactive frontend tools (reorder, sign, redact, metadata)."""
    storage = StorageService()
    rec = await storage.get_owned_file(
        db, file_id, user_id=actor.user_id, guest_session_id=actor.guest_session_id
    )
    path = storage.resolve_path(rec.stored_path)
    from app.engines.common import open_fitz_doc

    def _inspect_sync() -> dict[str, Any]:
        doc = open_fitz_doc(path)
        try:
            pages = [
                {"page": idx + 1, "width": round(doc[idx].rect.width, 1), "height": round(doc[idx].rect.height, 1)}
                for idx in range(doc.page_count)
            ]
            meta = dict(doc.metadata or {})
            return {"file_id": str(file_id), "page_count": doc.page_count, "pages": pages, "metadata": meta}
        finally:
            doc.close()

    return await asyncio.to_thread(_inspect_sync)


@router.get("/thumbnail/{file_id}/{page_num}")
async def pdf_page_thumbnail(
    file_id: uuid.UUID,
    page_num: int,
    dpi: int = Query(default=72, ge=36, le=150),
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
):
    from app.engines.common import open_fitz_doc

    storage = StorageService()
    rec = await storage.get_owned_file(
        db, file_id, user_id=actor.user_id, guest_session_id=actor.guest_session_id
    )
    path = storage.resolve_path(rec.stored_path)

    def _render_thumb() -> bytes:
        doc = open_fitz_doc(path)
        try:
            if page_num < 1 or page_num > doc.page_count:
                raise ValidationError(f"Page {page_num} out of bounds.")
            pix = doc[page_num - 1].get_pixmap(dpi=dpi)
            return pix.tobytes("png")
        finally:
            doc.close()

    png_bytes = await asyncio.to_thread(_render_thumb)
    return Response(content=png_bytes, media_type="image/png")


@router.post("/run/{tool_slug}", response_model=ProcessingJobOut)
async def run_pdf_tool(
    tool_slug: str,
    payload: ToolExecutionRequest,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> ProcessingJobOut:
    processor = PDF_PROCESSORS.get(tool_slug)
    if not processor:
        raise NotFoundError(f"PDF tool '{tool_slug}' does not exist.")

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

    if not input_files and tool_slug not in OPTIONAL_UPLOAD_SLUGS:
        raise ValidationError("Please upload at least one file before running this PDF tool.")

    job = await coordinator.create_job(
        db,
        tool_slug=tool_slug,
        category="pdf",
        input_files=input_files,
        parameters=payload.parameters,
        user_id=actor.user_id,
        guest_session_id=actor.guest_session_id,
    )
    await coordinator.run_sync_or_async(
        db, job=job, processor=processor, input_files=input_files, background=payload.background
    )
    return await serialize_job(db, job)
