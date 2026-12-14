"""Unified Google Drive and Google Calendar integration endpoints across OfficeHub."""

from __future__ import annotations

import asyncio
import re
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Actor, get_optional_actor, require_user
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import NotFoundError
from app.models.user import User
from app.models.workspace import Task
from app.schemas.jobs import UploadedFileOut
from app.services.google_workspace_service import (
    create_calendar_event,
    delete_calendar_event,
    download_drive_file,
    list_calendar_events,
    list_drive_files,
    upload_file_to_drive,
)
from app.services.storage_service import StorageService
from app.utils.file_security import scan_bytes_with_clamav, validate_uploaded_bytes

router = APIRouter(prefix="/google", tags=["Google Workspace"])

_GOOGLE_WORKSPACE_SCOPES = [
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/calendar.events",
]


@router.get("/config")
async def google_workspace_config(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    """Return public Google OAuth Client ID and scopes for Drive & Calendar connection."""
    return {
        "client_id": settings.GOOGLE_CLIENT_ID.strip(),
        "scopes": _GOOGLE_WORKSPACE_SCOPES,
    }

_TIME_SLOT_RE = re.compile(r"^\s*(\d{1,2})(?::(\d{2}))?\s*(AM|PM)?\s*$", re.IGNORECASE)


class DriveImportRequest(BaseModel):
    google_file_id: str = Field(min_length=4, max_length=160)


class DriveExportRequest(BaseModel):
    file_id: uuid.UUID
    folder_id: str | None = Field(default=None, max_length=160)
    custom_name: str | None = Field(default=None, max_length=180)


class CalendarEventCreateRequest(BaseModel):
    summary: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    location: str = Field(default="", max_length=200)
    start_iso: str = Field(min_length=10, max_length=64)
    end_iso: str = Field(min_length=10, max_length=64)
    all_day: bool = False


class SyncTaskRequest(BaseModel):
    duration_minutes: int = Field(default=60, ge=15, le=480)
    timezone_offset_minutes: int = Field(default=0, ge=-720, le=840)


def _parse_task_window(
    planner_date: date | None,
    planner_slot: str | None,
    duration_minutes: int,
    tz_offset_minutes: int,
) -> tuple[str, str, bool]:
    base_date = planner_date or datetime.now(timezone.utc).date()
    tz = timezone(timedelta(minutes=tz_offset_minutes))
    match = _TIME_SLOT_RE.match(planner_slot or "")
    if not match:
        start_day = base_date.isoformat()
        end_day = (base_date + timedelta(days=1)).isoformat()
        return start_day, end_day, True

    hour = int(match.group(1))
    minute = int(match.group(2) or 0)
    ampm = (match.group(3) or "").upper()
    if ampm == "PM" and hour < 12:
        hour += 12
    elif ampm == "AM" and hour == 12:
        hour = 0
    hour = min(max(hour, 0), 23)
    minute = min(max(minute, 0), 59)

    start_dt = datetime.combine(base_date, time(hour=hour, minute=minute), tzinfo=tz)
    end_dt = start_dt + timedelta(minutes=duration_minutes)
    return start_dt.isoformat(), end_dt.isoformat(), False


@router.get("/drive/files")
async def drive_list_files(
    q: str = Query(default="", max_length=120),
    page_size: int = Query(default=25, ge=1, le=50),
    x_google_access_token: str | None = Header(default=None, alias="X-Google-Access-Token"),
    _actor: Actor = Depends(get_optional_actor),
) -> dict[str, Any]:
    files = await list_drive_files(x_google_access_token or "", query=q, page_size=page_size)
    return {"files": files}


@router.post("/drive/import", response_model=UploadedFileOut)
async def drive_import_file(
    payload: DriveImportRequest,
    x_google_access_token: str | None = Header(default=None, alias="X-Google-Access-Token"),
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UploadedFileOut:
    """Import a Google Drive file (or Google Doc/Sheet/Slide export) into sandboxed OfficeHub storage."""
    raw_name, _mime_hint, data = await download_drive_file(
        x_google_access_token or "",
        payload.google_file_id,
        max_bytes=settings.max_upload_bytes,
    )
    safe_name, detected_mime = validate_uploaded_bytes(
        data,
        raw_name,
        max_bytes=settings.max_upload_bytes,
    )
    await asyncio.to_thread(scan_bytes_with_clamav, data, settings)

    storage = StorageService(settings)
    rec = await storage.save_bytes(
        db,
        data=data,
        filename=safe_name,
        mime_type=detected_mime,
        user_id=actor.user.id if actor.user else None,
        guest_session_id=actor.guest_session_id,
        is_output=False,
    )
    await db.commit()
    await db.refresh(rec)
    return UploadedFileOut.model_validate(rec)


@router.post("/drive/export")
async def drive_export_file(
    payload: DriveExportRequest,
    x_google_access_token: str | None = Header(default=None, alias="X-Google-Access-Token"),
    actor: Actor = Depends(get_optional_actor),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Upload any owned OfficeHub upload/output artifact directly to the user's Google Drive."""
    storage = StorageService(settings)
    rec = await storage.get_owned_file(
        db,
        payload.file_id,
        user_id=actor.user.id if actor.user else None,
        guest_session_id=actor.guest_session_id,
    )
    path = storage.resolve_path(rec.stored_path)
    data = await asyncio.to_thread(path.read_bytes)
    target_name = (payload.custom_name or rec.original_filename).strip() or rec.original_filename
    uploaded = await upload_file_to_drive(
        x_google_access_token or "",
        filename=target_name,
        mime_type=rec.mime_type,
        data=data,
        folder_id=payload.folder_id,
    )
    return uploaded


@router.get("/calendar/events")
async def calendar_list_events(
    days_ahead: int = Query(default=14, ge=1, le=90),
    max_results: int = Query(default=25, ge=1, le=50),
    x_google_access_token: str | None = Header(default=None, alias="X-Google-Access-Token"),
    _actor: Actor = Depends(get_optional_actor),
) -> dict[str, Any]:
    events = await list_calendar_events(
        x_google_access_token or "",
        days_ahead=days_ahead,
        max_results=max_results,
    )
    return {"events": events}


@router.post("/calendar/events", status_code=201)
async def calendar_create_event(
    payload: CalendarEventCreateRequest,
    x_google_access_token: str | None = Header(default=None, alias="X-Google-Access-Token"),
    _actor: Actor = Depends(get_optional_actor),
) -> dict[str, Any]:
    event = await create_calendar_event(
        x_google_access_token or "",
        summary=payload.summary,
        start_iso=payload.start_iso,
        end_iso=payload.end_iso,
        description=payload.description,
        location=payload.location,
        all_day=payload.all_day,
    )
    return {"event": event}


@router.post("/calendar/sync-task/{task_id}")
async def calendar_sync_task(
    task_id: uuid.UUID,
    payload: SyncTaskRequest,
    x_google_access_token: str | None = Header(default=None, alias="X-Google-Access-Token"),
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    task = (await db.execute(select(Task).where(Task.id == task_id, Task.user_id == user.id))).scalar_one_or_none()
    if not task:
        raise NotFoundError("Task not found.")

    start_iso, end_iso, all_day = _parse_task_window(
        task.planner_date,
        task.planner_slot,
        payload.duration_minutes,
        payload.timezone_offset_minutes,
    )
    desc_parts = [p for p in [task.description.strip(), f"Priority: {task.priority}", "Synced from OfficeHub Planner"] if p]
    event = await create_calendar_event(
        x_google_access_token or "",
        summary=task.title,
        start_iso=start_iso,
        end_iso=end_iso,
        description="\n".join(desc_parts),
        all_day=all_day,
    )
    return {"synced": True, "task_id": str(task.id), "event": event}


@router.delete("/calendar/events/{event_id}")
async def calendar_delete_event(
    event_id: str,
    x_google_access_token: str | None = Header(default=None, alias="X-Google-Access-Token"),
    _actor: Actor = Depends(get_optional_actor),
) -> dict[str, bool]:
    await delete_calendar_event(x_google_access_token or "", event_id)
    return {"deleted": True}


@router.get("/calendar/tasks.ics")
async def export_tasks_ics(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Export all OfficeHub planner tasks as a standard .ics calendar subscription/import file."""
    rows = (
        await db.execute(select(Task).where(Task.user_id == user.id).order_by(Task.created_at.desc()))
    ).scalars().all()
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//OfficeHub//Productivity Planner//EN",
        "CALSCALE:GREGORIAN",
    ]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    for t in rows:
        day = (t.planner_date or t.created_at.date()).strftime("%Y%m%d")
        next_day = ((t.planner_date or t.created_at.date()) + timedelta(days=1)).strftime("%Y%m%d")
        summary = t.title.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", " ")
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{t.id}@officehub.app",
                f"DTSTAMP:{stamp}",
                f"DTSTART;VALUE=DATE:{day}",
                f"DTEND;VALUE=DATE:{next_day}",
                f"SUMMARY:{summary}",
                f"DESCRIPTION:Priority: {t.priority} | Status: {t.status}",
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    ics_payload = "\r\n".join(lines) + "\r\n"
    return Response(
        content=ics_payload,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="officehub_schedule.ics"'},
    )
