"""Tests for unified Google Drive & Google Calendar API integration."""

from __future__ import annotations

import io
import zipfile

import pytest
from httpx import AsyncClient


def _minimal_docx_bytes() -> bytes:
    import docx

    buf = io.BytesIO()
    d = docx.Document()
    d.add_paragraph("Google Docs Export Sample Content")
    d.save(buf)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_google_workspace_requires_token_and_exports_ics(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "45227198510-testclient.apps.googleusercontent.com")
    from app.core.config import get_settings

    get_settings.cache_clear()
    cfg = await client.get("/api/v1/google/config")
    assert cfg.status_code == 200
    assert cfg.json()["client_id"] == "45227198510-testclient.apps.googleusercontent.com"

    # Missing Google token should cleanly return 401
    missing = await client.get("/api/v1/google/drive/files")
    assert missing.status_code == 401

    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "gcal_ics@example.com", "password": "Password123!", "full_name": "ICS User"},
    )
    hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    await client.post(
        "/api/v1/productivity/tasks",
        headers=hdr,
        json={"title": "Review Q4 Budget", "planner_date": "2026-12-20", "planner_slot": "09:30 AM"},
    )

    ics = await client.get("/api/v1/google/calendar/tasks.ics", headers=hdr)
    assert ics.status_code == 200
    assert "BEGIN:VCALENDAR" in ics.text
    assert "SUMMARY:Review Q4 Budget" in ics.text


@pytest.mark.asyncio
async def test_google_drive_and_calendar_flows(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "gworkspace@example.com", "password": "Password123!", "full_name": "Workspace User"},
    )
    auth_hdr = {
        "Authorization": f"Bearer {reg.json()['access_token']}",
        "X-Google-Access-Token": "ya29.fake-google-oauth-token",
    }

    async def _fake_list_drive(tok: str, *, query: str = "", page_size: int = 25):
        assert tok == "ya29.fake-google-oauth-token"
        return [
            {
                "id": "gfile_12345678",
                "name": "Project Spec",
                "mime_type": "application/vnd.google-apps.document",
                "size": None,
                "modified_time": "2026-12-14T10:00:00Z",
                "web_view_link": "https://drive.google.com/file/d/gfile_12345678/view",
                "is_google_doc": True,
                "export_extension": ".docx",
            }
        ]

    docx_bytes = _minimal_docx_bytes()
    assert zipfile.is_zipfile(io.BytesIO(docx_bytes))

    async def _fake_download_drive(tok: str, file_id: str, *, max_bytes: int):
        assert file_id == "gfile_12345678"
        return "Project Spec.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", docx_bytes

    async def _fake_upload_drive(tok: str, *, filename: str, mime_type: str, data: bytes, folder_id=None):
        assert filename == "Project Spec.docx"
        assert len(data) == len(docx_bytes)
        return {
            "google_file_id": "gfile_uploaded_999",
            "name": filename,
            "mime_type": mime_type,
            "web_view_link": "https://drive.google.com/file/d/gfile_uploaded_999/view",
        }

    async def _fake_list_cal(tok: str, *, days_ahead: int = 14, max_results: int = 25):
        return [
            {
                "id": "evt_100",
                "summary": "Design Sync",
                "description": "",
                "location": "Meet",
                "start": "2026-12-15T10:00:00Z",
                "end": "2026-12-15T11:00:00Z",
                "all_day": False,
                "html_link": "https://calendar.google.com/event?eid=evt_100",
                "status": "confirmed",
            }
        ]

    async def _fake_create_cal(
        tok: str,
        *,
        summary: str,
        start_iso: str,
        end_iso: str,
        description: str = "",
        location: str = "",
        all_day: bool = False,
    ):
        return {
            "id": "evt_created_200",
            "summary": summary,
            "description": description,
            "location": location,
            "start": start_iso,
            "end": end_iso,
            "all_day": all_day,
            "html_link": "https://calendar.google.com/event?eid=evt_created_200",
            "status": "confirmed",
        }

    async def _fake_delete_cal(tok: str, event_id: str) -> None:
        assert event_id == "evt_created_200"

    monkeypatch.setattr("app.api.v1.google.list_drive_files", _fake_list_drive)
    monkeypatch.setattr("app.api.v1.google.download_drive_file", _fake_download_drive)
    monkeypatch.setattr("app.api.v1.google.upload_file_to_drive", _fake_upload_drive)
    monkeypatch.setattr("app.api.v1.google.list_calendar_events", _fake_list_cal)
    monkeypatch.setattr("app.api.v1.google.create_calendar_event", _fake_create_cal)
    monkeypatch.setattr("app.api.v1.google.delete_calendar_event", _fake_delete_cal)

    # 1. List Drive
    listed = await client.get("/api/v1/google/drive/files", headers=auth_hdr)
    assert listed.status_code == 200
    assert listed.json()["files"][0]["id"] == "gfile_12345678"

    # 2. Import from Drive -> persists as real OfficeHub UploadedFile
    imported = await client.post("/api/v1/google/drive/import", headers=auth_hdr, json={"google_file_id": "gfile_12345678"})
    assert imported.status_code == 200
    file_id = imported.json()["id"]
    assert imported.json()["original_filename"] == "Project Spec.docx"

    # 3. Export owned file back to Google Drive
    exported = await client.post("/api/v1/google/drive/export", headers=auth_hdr, json={"file_id": file_id})
    assert exported.status_code == 200
    assert exported.json()["google_file_id"] == "gfile_uploaded_999"

    # 4. Calendar list + task sync + create + delete
    events = await client.get("/api/v1/google/calendar/events", headers=auth_hdr)
    assert events.status_code == 200
    assert events.json()["events"][0]["summary"] == "Design Sync"

    task = await client.post(
        "/api/v1/productivity/tasks",
        headers=auth_hdr,
        json={"title": "Send Weekly Deck", "planner_date": "2026-12-16", "planner_slot": "02:30 PM"},
    )
    task_id = task.json()["id"]
    synced = await client.post(
        f"/api/v1/google/calendar/sync-task/{task_id}",
        headers=auth_hdr,
        json={"duration_minutes": 45, "timezone_offset_minutes": 330},
    )
    assert synced.status_code == 200
    assert synced.json()["synced"] is True
    assert synced.json()["event"]["summary"] == "Send Weekly Deck"
    assert "14:30:00" in synced.json()["event"]["start"]

    deleted = await client.delete("/api/v1/google/calendar/events/evt_created_200", headers=auth_hdr)
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
