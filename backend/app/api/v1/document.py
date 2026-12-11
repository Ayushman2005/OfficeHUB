"""Document tools API router."""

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
from app.engines import document_engine
from app.models.files import UploadedFile
from app.schemas.jobs import ProcessingJobOut
from app.services.job_service import JobCoordinator
from app.services.storage_service import StorageService

router = APIRouter(prefix="/document", tags=["Document Tools"])


class DocumentToolRequest(BaseModel):
    file_ids: list[uuid.UUID] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    background: bool = False


DOCUMENT_PROCESSORS = {
    "docx-viewer": document_engine.view_or_save_docx,
    "word-to-txt": document_engine.word_to_txt,
    "txt-to-word": document_engine.txt_to_word,
    "markdown-studio": document_engine.markdown_convert,
    "doc-compare": document_engine.compare_documents,
    "text-utilities": document_engine.text_utilities,
    "docx-metadata": document_engine.docx_metadata,
    "resume-builder": document_engine.build_resume,
    "invoice-generator": document_engine.build_invoice,
    "letter-generator": document_engine.build_letter,
    "certificate-generator": document_engine.build_certificate,
}

NO_UPLOAD_REQUIRED = {
    "docx-viewer",
    "txt-to-word",
    "markdown-studio",
    "doc-compare",
    "text-utilities",
    "resume-builder",
    "invoice-generator",
    "letter-generator",
    "certificate-generator",
}


@router.post("/run/{tool_slug}", response_model=ProcessingJobOut)
async def run_document_tool(
    tool_slug: str,
    payload: DocumentToolRequest,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> ProcessingJobOut:
    processor = DOCUMENT_PROCESSORS.get(tool_slug)
    if not processor:
        raise NotFoundError(f"Document tool '{tool_slug}' does not exist.")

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

    if not input_files and tool_slug not in NO_UPLOAD_REQUIRED:
        raise ValidationError("Please upload a file before running this tool.")

    job = await coordinator.create_job(
        db,
        tool_slug=tool_slug,
        category="document",
        input_files=input_files,
        parameters=payload.parameters,
        user_id=actor.user_id,
        guest_session_id=actor.guest_session_id,
    )
    await coordinator.run_sync_or_async(
        db, job=job, processor=processor, input_files=input_files, background=payload.background
    )
    return await serialize_job(db, job)
