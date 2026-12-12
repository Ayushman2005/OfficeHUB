"""Spreadsheet and tabular data tools API router."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Actor, get_optional_actor
from app.api.v1.jobs import serialize_job
from app.core.database import get_db
from app.core.exceptions import NotFoundError, ValidationError
from app.engines import spreadsheet_engine
from app.models.files import UploadedFile
from app.schemas.jobs import ProcessingJobOut
from app.services.job_service import JobCoordinator
from app.services.storage_service import StorageService

router = APIRouter(prefix="/spreadsheet", tags=["Spreadsheet & Data Tools"])


class SpreadsheetToolRequest(BaseModel):
    file_ids: list[uuid.UUID] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    background: bool = False


SPREADSHEET_PROCESSORS = {
    "spreadsheet-studio": spreadsheet_engine.transform_spreadsheet,
    "excel-merge": spreadsheet_engine.merge_excel_files,
    "excel-split": spreadsheet_engine.split_excel_sheets,
}


@router.get("/inspect/{file_id}")
async def inspect_spreadsheet_file(
    file_id: uuid.UUID,
    sheet_name: str | None = Query(default=None),
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    storage = StorageService()
    rec = await storage.get_owned_file(
        db, file_id, user_id=actor.user_id, guest_session_id=actor.guest_session_id
    )
    path = storage.resolve_path(rec.stored_path)
    return await asyncio.to_thread(spreadsheet_engine.inspect_spreadsheet, path, sheet_name=sheet_name)


@router.post("/run/{tool_slug}", response_model=ProcessingJobOut)
async def run_spreadsheet_tool(
    tool_slug: str,
    payload: SpreadsheetToolRequest,
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
) -> ProcessingJobOut:
    processor = SPREADSHEET_PROCESSORS.get(tool_slug)
    if not processor:
        raise NotFoundError(f"Spreadsheet tool '{tool_slug}' does not exist.")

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
        raise ValidationError("Please upload a spreadsheet, CSV, or JSON file.")

    job = await coordinator.create_job(
        db,
        tool_slug=tool_slug,
        category="spreadsheet",
        input_files=input_files,
        parameters=payload.parameters,
        user_id=actor.user_id,
        guest_session_id=actor.guest_session_id,
    )
    await coordinator.run_sync_or_async(
        db, job=job, processor=processor, input_files=input_files, background=payload.background
    )
    return await serialize_job(db, job)
