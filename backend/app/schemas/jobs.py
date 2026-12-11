"""Schemas for file uploads, jobs, history, catalog, and recommendations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class UploadedFileOut(BaseModel):
    id: uuid.UUID
    original_filename: str
    mime_type: str
    sha256_checksum: str
    size_bytes: int
    is_output: bool
    expires_at: datetime
    created_at: datetime

    model_config = {"from_attributes": True}


class ProcessingJobOut(BaseModel):
    id: uuid.UUID
    tool_slug: str
    category: str
    status: str
    progress: int
    stage_message: str
    input_file_ids: list[str]
    output_file_ids: list[str]
    output_files: list[UploadedFileOut] = Field(default_factory=list)
    result_metadata: dict[str, Any]
    engine_used: str
    error_code: str | None = None
    error_message: str | None = None
    duration_ms: int | None = None
    expires_at: datetime
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ProcessingHistoryOut(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID | None = None
    tool_slug: str
    category: str
    input_summary: str
    output_summary: str
    original_bytes: int
    processed_bytes: int
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class FavoriteToggleRequest(BaseModel):
    tool_slug: str = Field(min_length=2, max_length=64)
