"""Google Drive and Google Calendar API v3 client helpers for OfficeHub."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import httpx

from app.core.exceptions import AuthenticationError, OfficeHubError, ValidationError
from app.core.logging import get_logger

logger = get_logger("officehub.google")

DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"
DRIVE_UPLOAD_BASE = "https://www.googleapis.com/upload/drive/v3"
CALENDAR_API_BASE = "https://www.googleapis.com/calendar/v3"

_GOOGLE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{4,160}$")

# Native Google Workspace MIME types -> Office export format
GOOGLE_EXPORT_MAP: dict[str, tuple[str, str]] = {
    "application/vnd.google-apps.document": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".docx",
    ),
    "application/vnd.google-apps.spreadsheet": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xlsx",
    ),
    "application/vnd.google-apps.presentation": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        ".pptx",
    ),
    "application/vnd.google-apps.drawing": ("image/png", ".png"),
}


def validate_google_token(token: str | None) -> str:
    clean = (token or "").strip()
    if not clean:
        raise AuthenticationError(
            "Google Workspace access token is required. Connect Google Drive & Calendar first."
        )
    if len(clean) > 4096 or any(ch.isspace() for ch in clean):
        raise AuthenticationError("Invalid Google Workspace access token format.")
    return clean


def validate_google_id(resource_id: str, label: str = "resource") -> str:
    clean = resource_id.strip()
    if not _GOOGLE_ID_RE.fullmatch(clean):
        raise ValidationError(f"Invalid Google {label} identifier.")
    return clean


def _raise_google_http_error(resp: httpx.Response, context: str) -> None:
    if resp.status_code in {401, 403}:
        raise AuthenticationError(
            "Google access expired or missing Drive/Calendar permissions. Reconnect your Google Workspace account."
        )
    detail = ""
    try:
        payload = resp.json()
        detail = str(payload.get("error", {}).get("message") or "")
    except Exception:
        detail = resp.text[:160]
    logger.warning(
        "Google API request failed",
        extra={"extra_data": {"context": context, "status_code": resp.status_code, "detail": detail[:180]}},
    )
    raise OfficeHubError(
        detail or f"Google {context} request failed (HTTP {resp.status_code}).",
        code="GOOGLE_API_ERROR",
        status_code=502,
    )


async def list_drive_files(
    access_token: str,
    *,
    query: str = "",
    page_size: int = 25,
) -> list[dict[str, Any]]:
    """List non-trashed files from the user's Google Drive."""
    tok = validate_google_token(access_token)
    clauses = ["trashed = false", "mimeType != 'application/vnd.google-apps.folder'"]
    clean_q = query.strip().replace("\\", "").replace("'", "")[:120]
    if clean_q:
        clauses.append(f"name contains '{clean_q}'")

    params = {
        "q": " and ".join(clauses),
        "pageSize": min(max(page_size, 1), 50),
        "orderBy": "modifiedTime desc",
        "fields": "files(id,name,mimeType,size,modifiedTime,webViewLink)",
        "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true",
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(
                f"{DRIVE_API_BASE}/files",
                params=params,
                headers={"Authorization": f"Bearer {tok}"},
            )
    except httpx.HTTPError as exc:
        raise OfficeHubError("Failed reaching Google Drive API.", code="GOOGLE_NETWORK_ERROR", status_code=502) from exc

    if resp.status_code >= 400:
        _raise_google_http_error(resp, "Drive list")

    items = []
    for f in resp.json().get("files", []):
        mime = str(f.get("mimeType") or "application/octet-stream")
        export_info = GOOGLE_EXPORT_MAP.get(mime)
        items.append(
            {
                "id": str(f.get("id") or ""),
                "name": str(f.get("name") or "Untitled"),
                "mime_type": mime,
                "size": int(f["size"]) if f.get("size") else None,
                "modified_time": f.get("modifiedTime"),
                "web_view_link": f.get("webViewLink"),
                "is_google_doc": export_info is not None,
                "export_extension": export_info[1] if export_info else None,
            }
        )
    return items


async def download_drive_file(
    access_token: str,
    file_id: str,
    *,
    max_bytes: int,
) -> tuple[str, str, bytes]:
    """Download a binary Drive file or export a Google Doc/Sheet/Slide into Office format."""
    tok = validate_google_token(access_token)
    gid = validate_google_id(file_id, "Drive file")
    headers = {"Authorization": f"Bearer {tok}"}

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            meta_resp = await client.get(
                f"{DRIVE_API_BASE}/files/{quote(gid, safe='')}",
                params={"fields": "id,name,mimeType,size", "supportsAllDrives": "true"},
                headers=headers,
            )
            if meta_resp.status_code >= 400:
                _raise_google_http_error(meta_resp, "Drive metadata")

            meta = meta_resp.json()
            name = str(meta.get("name") or "drive_file")
            mime = str(meta.get("mimeType") or "application/octet-stream")
            declared_size = int(meta["size"]) if meta.get("size") else 0
            if declared_size > max_bytes:
                raise ValidationError(
                    f"Google Drive file exceeds server limit of {round(max_bytes / (1024 * 1024), 2)} MB."
                )

            export_spec = GOOGLE_EXPORT_MAP.get(mime)
            if export_spec:
                target_mime, ext = export_spec
                if not name.lower().endswith(ext):
                    name = f"{name}{ext}"
                dl_resp = await client.get(
                    f"{DRIVE_API_BASE}/files/{quote(gid, safe='')}/export",
                    params={"mimeType": target_mime},
                    headers=headers,
                )
            else:
                dl_resp = await client.get(
                    f"{DRIVE_API_BASE}/files/{quote(gid, safe='')}",
                    params={"alt": "media", "supportsAllDrives": "true"},
                    headers=headers,
                )
    except httpx.HTTPError as exc:
        raise OfficeHubError("Failed downloading file from Google Drive.", code="GOOGLE_NETWORK_ERROR", status_code=502) from exc

    if dl_resp.status_code >= 400:
        _raise_google_http_error(dl_resp, "Drive download")

    data = dl_resp.content
    if len(data) > max_bytes:
        raise ValidationError(
            f"Google Drive file exceeds server limit of {round(max_bytes / (1024 * 1024), 2)} MB."
        )
    return name, (export_spec[0] if export_spec else mime), data


async def upload_file_to_drive(
    access_token: str,
    *,
    filename: str,
    mime_type: str,
    data: bytes,
    folder_id: str | None = None,
) -> dict[str, Any]:
    """Upload raw bytes to Google Drive v3 using multipart/related encoding."""
    tok = validate_google_token(access_token)
    metadata: dict[str, Any] = {"name": filename}
    if folder_id:
        metadata["parents"] = [validate_google_id(folder_id, "Drive folder")]

    boundary = "officehub_drive_multipart_7e9a2c"
    body = (
        f"--{boundary}\r\n"
        "Content-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{json.dumps(metadata)}\r\n"
        f"--{boundary}\r\n"
        f"Content-Type: {mime_type or 'application/octet-stream'}\r\n\r\n"
    ).encode("utf-8") + data + f"\r\n--{boundary}--\r\n".encode("utf-8")

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                f"{DRIVE_UPLOAD_BASE}/files",
                params={"uploadType": "multipart", "fields": "id,name,mimeType,size,webViewLink"},
                headers={
                    "Authorization": f"Bearer {tok}",
                    "Content-Type": f"multipart/related; boundary={boundary}",
                },
                content=body,
            )
    except httpx.HTTPError as exc:
        raise OfficeHubError("Failed uploading file to Google Drive.", code="GOOGLE_NETWORK_ERROR", status_code=502) from exc

    if resp.status_code >= 400:
        _raise_google_http_error(resp, "Drive upload")

    out = resp.json()
    return {
        "google_file_id": out.get("id", ""),
        "name": out.get("name", filename),
        "mime_type": out.get("mimeType", mime_type),
        "web_view_link": out.get("webViewLink"),
    }


async def list_calendar_events(
    access_token: str,
    *,
    days_ahead: int = 14,
    max_results: int = 25,
) -> list[dict[str, Any]]:
    """Fetch upcoming events from the user's primary Google Calendar."""
    tok = validate_google_token(access_token)
    now = datetime.now(timezone.utc)
    time_min = (now - timedelta(hours=12)).isoformat()
    time_max = (now + timedelta(days=min(max(days_ahead, 1), 90))).isoformat()

    params = {
        "timeMin": time_min,
        "timeMax": time_max,
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": min(max(max_results, 1), 50),
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(
                f"{CALENDAR_API_BASE}/calendars/primary/events",
                params=params,
                headers={"Authorization": f"Bearer {tok}"},
            )
    except httpx.HTTPError as exc:
        raise OfficeHubError("Failed reaching Google Calendar API.", code="GOOGLE_NETWORK_ERROR", status_code=502) from exc

    if resp.status_code >= 400:
        _raise_google_http_error(resp, "Calendar list")

    events = []
    for ev in resp.json().get("items", []):
        start_obj = ev.get("start") or {}
        end_obj = ev.get("end") or {}
        all_day = "date" in start_obj and "dateTime" not in start_obj
        events.append(
            {
                "id": str(ev.get("id") or ""),
                "summary": str(ev.get("summary") or "(No title)"),
                "description": str(ev.get("description") or ""),
                "location": str(ev.get("location") or ""),
                "start": start_obj.get("dateTime") or start_obj.get("date") or "",
                "end": end_obj.get("dateTime") or end_obj.get("date") or "",
                "all_day": all_day,
                "html_link": ev.get("htmlLink"),
                "status": ev.get("status", "confirmed"),
            }
        )
    return events


async def create_calendar_event(
    access_token: str,
    *,
    summary: str,
    start_iso: str,
    end_iso: str,
    description: str = "",
    location: str = "",
    all_day: bool = False,
) -> dict[str, Any]:
    """Create a calendar event in the user's primary Google Calendar."""
    tok = validate_google_token(access_token)
    body: dict[str, Any] = {
        "summary": summary.strip(),
        "description": description.strip(),
        "location": location.strip(),
    }
    if all_day:
        body["start"] = {"date": start_iso[:10]}
        body["end"] = {"date": end_iso[:10]}
    else:
        body["start"] = {"dateTime": start_iso}
        body["end"] = {"dateTime": end_iso}

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{CALENDAR_API_BASE}/calendars/primary/events",
                json=body,
                headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
            )
    except httpx.HTTPError as exc:
        raise OfficeHubError("Failed creating Google Calendar event.", code="GOOGLE_NETWORK_ERROR", status_code=502) from exc

    if resp.status_code >= 400:
        _raise_google_http_error(resp, "Calendar create")

    ev = resp.json()
    start_obj = ev.get("start") or {}
    end_obj = ev.get("end") or {}
    return {
        "id": str(ev.get("id") or ""),
        "summary": str(ev.get("summary") or summary),
        "description": str(ev.get("description") or ""),
        "location": str(ev.get("location") or ""),
        "start": start_obj.get("dateTime") or start_obj.get("date") or "",
        "end": end_obj.get("dateTime") or end_obj.get("date") or "",
        "all_day": all_day,
        "html_link": ev.get("htmlLink"),
        "status": ev.get("status", "confirmed"),
    }


async def delete_calendar_event(access_token: str, event_id: str) -> None:
    """Delete an event from the user's primary Google Calendar."""
    tok = validate_google_token(access_token)
    eid = validate_google_id(event_id, "Calendar event")
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.delete(
                f"{CALENDAR_API_BASE}/calendars/primary/events/{quote(eid, safe='')}",
                headers={"Authorization": f"Bearer {tok}"},
            )
    except httpx.HTTPError as exc:
        raise OfficeHubError("Failed deleting Google Calendar event.", code="GOOGLE_NETWORK_ERROR", status_code=502) from exc

    if resp.status_code >= 400 and resp.status_code != 404:
        _raise_google_http_error(resp, "Calendar delete")
