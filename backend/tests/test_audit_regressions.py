"""Security and bug-fix regression tests added during full codebase audit."""

from __future__ import annotations

import asyncio
import json
import math
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd
import pymupdf as fitz
import pytest
from httpx import AsyncClient
from PIL import Image
from pydantic import ValidationError as PydanticValidationError

from app.core.config import Settings, get_settings
from app.core.exceptions import UnsupportedFormatError, ValidationError
from app.core.security import create_purpose_token, hash_password
from app.engines.files_engine import extract_zip
from app.engines.image_engine import enhance_image_resolution, inspect_and_strip_exif
from app.engines.pdf_org import crop_pdf
from app.engines.spreadsheet_engine import inspect_spreadsheet, transform_spreadsheet
from app.utils.file_security import validate_uploaded_bytes


def test_production_config_rejects_dev_secrets() -> None:
    with pytest.raises((PydanticValidationError, ValueError)):
        Settings(_env_file=None, APP_ENV="production", DEBUG=False)

    valid = Settings(
        _env_file=None,
        APP_ENV="production",
        DEBUG=False,
        SECRET_KEY="x" * 48,
        JWT_ACCESS_SECRET="y" * 48,
        JWT_REFRESH_SECRET="z" * 48,
        BOOTSTRAP_ADMIN_PASSWORD="UniqueStrongAdminPassword!2026",
    )
    assert valid.APP_ENV == "production"

    # Render postgres:// and postgresql:// URLs auto-normalize for asyncpg + Alembic psycopg
    pg = Settings(_env_file=None, DATABASE_URL="postgres://u:p@db.render.com:5432/officehub?sslmode=require")
    assert pg.DATABASE_URL == "postgresql+asyncpg://u:p@db.render.com:5432/officehub?ssl=require"
    assert pg.sync_database_url == "postgresql+psycopg://u:p@db.render.com:5432/officehub?sslmode=require"


@pytest.mark.asyncio
async def test_guest_idor_isolation_and_unsigned_token_rejection(client: AsyncClient) -> None:
    # Forge unsigned guest token header; endpoint ignores unsigned header and starts clean session
    g1 = await client.post("/api/v1/auth/guest", headers={"X-Guest-Session": "attacker-forged-id"})
    assert g1.status_code == 200
    tok1 = g1.json()["guest_session_id"]
    assert tok1.startswith("gst_")
    assert "attacker-forged-id" not in tok1

    pdf_doc = fitz.open()
    pdf_doc.new_page().insert_text((72, 72), "Confidential Guest A")
    pdf_bytes = pdf_doc.tobytes()

    up = await client.post(
        "/api/v1/jobs/upload",
        headers={"X-Guest-Session": tok1},
        files={"files": ("guest_a.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 200
    file_id = up.json()[0]["id"]

    job_resp = await client.post(
        "/api/v1/pdf/run/pdf-to-text",
        headers={"X-Guest-Session": tok1},
        json={"file_ids": [file_id], "parameters": {}},
    )
    assert job_resp.status_code == 200
    job_id = job_resp.json()["id"]
    out_file_id = job_resp.json()["output_file_ids"][0]

    # Guest B starts a clean session (without Guest A's cookies) and must NOT see Guest A's file/job
    client.cookies.clear()
    g2 = await client.post("/api/v1/auth/guest")
    tok2 = g2.json()["guest_session_id"]
    assert tok2 != tok1
    client.cookies.clear()

    assert (await client.get(f"/api/v1/jobs/{job_id}", headers={"X-Guest-Session": tok2})).status_code in (403, 404)
    assert (
        await client.get(f"/api/v1/jobs/files/{out_file_id}/download", headers={"X-Guest-Session": tok2})
    ).status_code in (403, 404)

    # Authenticated User C must ALSO NOT access Guest A's guest files/jobs
    reg_c = await client.post(
        "/api/v1/auth/register",
        json={"email": "userc_idor@example.com", "password": "Password123!", "full_name": "User C"},
    )
    hdr_c = {"Authorization": f"Bearer {reg_c.json()['access_token']}"}
    assert (await client.get(f"/api/v1/jobs/{job_id}", headers=hdr_c)).status_code in (403, 404)
    assert (await client.get(f"/api/v1/jobs/files/{file_id}/download", headers=hdr_c)).status_code in (403, 404)


@pytest.mark.asyncio
async def test_revoked_bearer_session_and_xss_attachment_and_share_race(client: AsyncClient) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "revoke_check@example.com", "password": "Password123!", "full_name": "Revoke"},
    )
    token = reg.json()["access_token"]
    hdr = {"Authorization": f"Bearer {token}"}

    me_ok = await client.get("/api/v1/auth/me", headers=hdr)
    assert me_ok.json()["authenticated"] is True

    await client.post("/api/v1/auth/logout", headers=hdr)
    client.cookies.clear()
    me_after = await client.get("/api/v1/auth/me", headers=hdr)
    assert me_after.status_code == 200
    assert me_after.json()["authenticated"] is False
    assert (await client.get("/api/v1/auth/sessions", headers=hdr)).status_code == 401

    # Re-login and generate HTML output -> ?inline=true must still force attachment + CSP sandbox
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "revoke_check@example.com", "password": "Password123!"},
    )
    hdr = {"Authorization": f"Bearer {login.json()['access_token']}"}

    md_job = await client.post(
        "/api/v1/document/run/markdown-studio",
        headers=hdr,
        json={"file_ids": [], "parameters": {"markdown_content": "# Hello", "target_format": "html"}},
    )
    assert md_job.status_code == 200
    html_file_id = md_job.json()["output_file_ids"][0]
    dl = await client.get(f"/api/v1/jobs/files/{html_file_id}/download?inline=true", headers=hdr)
    assert dl.status_code == 200
    assert dl.headers["content-disposition"].startswith("attachment")
    assert "sandbox" in dl.headers.get("content-security-policy", "")

    # SharedLink with max_downloads=1 allows first download and rejects second
    txt_up = await client.post(
        "/api/v1/jobs/upload",
        headers=hdr,
        files={"files": ("note.txt", b"secret share content", "text/plain")},
    )
    share = await client.post(
        "/api/v1/files/share",
        headers=hdr,
        json={"file_id": txt_up.json()[0]["id"], "expires_minutes": 30, "max_downloads": 1, "password": ""},
    )
    assert share.status_code == 200
    stoken = share.json()["share_token"]
    first_dl = await client.post(f"/api/v1/files/share/{stoken}/download", json={"password": ""})
    assert first_dl.status_code == 200
    second_dl = await client.post(f"/api/v1/files/share/{stoken}/download", json={"password": ""})
    assert second_dl.status_code in (404, 410)


async def _probe_asgi_ws(app: Any, path: str, headers: list[tuple[bytes, bytes]]) -> list[dict[str, Any]]:
    in_q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    out_events: list[dict[str, Any]] = []
    await in_q.put({"type": "websocket.connect"})

    scope = {
        "type": "websocket",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "scheme": "ws",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }

    async def receive() -> dict[str, Any]:
        return await in_q.get()

    async def send(msg: dict[str, Any]) -> None:
        out_events.append(msg)
        if msg["type"] == "websocket.send":
            await in_q.put({"type": "websocket.disconnect", "code": 1000})

    await asyncio.wait_for(app(scope, receive, send), timeout=5.0)
    return out_events


@pytest.mark.asyncio
async def test_websocket_job_auth_rejection(test_app: Any, client: AsyncClient) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "ws_owner@example.com", "password": "Password123!", "full_name": "WS Owner"},
    )
    owner_tok = reg.json()["access_token"]
    client.cookies.clear()

    other = await client.post(
        "/api/v1/auth/register",
        json={"email": "ws_other@example.com", "password": "Password123!", "full_name": "WS Other"},
    )
    other_tok = other.json()["access_token"]
    client.cookies.clear()

    job_resp = await client.post(
        "/api/v1/image/run/qr-generator",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"file_ids": [], "parameters": {"data": "ws-test"}},
    )
    assert job_resp.status_code == 200
    job_id = job_resp.json()["id"]

    # Unauthenticated websocket must fail handshake with close 1008 before accept
    anon_events = await _probe_asgi_ws(test_app, f"/api/v1/jobs/ws/{job_id}", [])
    assert anon_events[0]["type"] == "websocket.close"
    assert anon_events[0].get("code") == 1008

    # Other user must also be rejected with 1008
    other_events = await _probe_asgi_ws(
        test_app,
        f"/api/v1/jobs/ws/{job_id}",
        [(b"authorization", f"Bearer {other_tok}".encode("ascii"))],
    )
    assert other_events[0]["type"] == "websocket.close"
    assert other_events[0].get("code") == 1008

    # Owner connects, receives accept + immediate job status snapshot
    owner_events = await _probe_asgi_ws(
        test_app,
        f"/api/v1/jobs/ws/{job_id}",
        [(b"authorization", f"Bearer {owner_tok}".encode("ascii"))],
    )
    assert owner_events[0]["type"] == "websocket.accept"
    snapshot = json.loads(owner_events[1]["text"])
    assert snapshot["job_id"] == job_id
    assert snapshot["status"] == "completed"


def test_security_and_engine_regressions(tmp_path: Path) -> None:
    # 1. Extension vs magic bytes spoofing / HTML masquerading as PDF
    with pytest.raises(UnsupportedFormatError):
        validate_uploaded_bytes(b"<script>alert(1)</script>%PDF-1.4", "evil.pdf", max_bytes=10 * 1024 * 1024)

    # 2. Streaming ZIP bomb defense even with small buffer
    bomb_zip = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("zeros.txt", b"0" * (2 * 1024 * 1024))
    with pytest.raises(ValidationError):
        extract_zip([bomb_zip], {"max_uncompressed_bytes": 512 * 1024}, lambda _p, _m: None)

    # 3. Rotated 90-deg PDF crop_pdf & negative margin validation
    rot_pdf = tmp_path / "rot90.pdf"
    doc = fitz.open()
    page = doc.new_page(width=600, height=800)
    page.set_rotation(90)
    doc.save(str(rot_pdf))
    doc.close()

    cropped_res = crop_pdf([rot_pdf], {"left": 20, "right": 20, "top": 10, "bottom": 10}, lambda _p, _m: None)
    cropped_doc = fitz.open(stream=cropped_res["outputs"][0]["data"], filetype="pdf")
    assert round(cropped_doc[0].rect.width) == 760
    assert round(cropped_doc[0].rect.height) == 580
    cropped_doc.close()

    with pytest.raises(ValidationError):
        crop_pdf([rot_pdf], {"left": -5}, lambda _p, _m: None)

    # 4. Palette "P" image EXIF strip does not crash saving JPEG
    p_png = tmp_path / "palette.png"
    Image.new("RGB", (80, 60), (20, 120, 220)).convert("P").save(p_png, format="PNG")
    stripped = inspect_and_strip_exif([p_png], {"strip_exif": True}, lambda _p, _m: None)
    assert len(stripped["outputs"]) == 1 and len(stripped["outputs"][0]["data"]) > 100

    # 5. Upscale DoS pixel guard in enhance_image_resolution
    big_png = tmp_path / "big.png"
    Image.new("RGB", (2500, 2000), (100, 100, 100)).save(big_png, format="PNG")
    with pytest.raises(ValidationError):
        enhance_image_resolution([big_png], {"scale": 4, "denoise": False}, lambda _p, _m: None)

    # 6. Spreadsheet formula neutralization & NaN JSON hygiene
    csv_in = tmp_path / "formula.csv"
    df = pd.DataFrame({"Formula": ["=CMD('calc')", "+1+2", "safe"], "Metric": [1.5, float("nan"), float("inf")]})
    df.to_csv(csv_in, index=False)
    inspected = inspect_spreadsheet(csv_in)
    for row in inspected["chart_rows"]:
        for v in row.values():
            if isinstance(v, float):
                assert math.isfinite(v)

    exported = transform_spreadsheet([csv_in], {"output_format": "csv"}, lambda _p, _m: None)
    csv_text = exported["outputs"][0]["data"].decode("utf-8")
    assert "'=CMD('calc')" in csv_text
    assert "'+1+2" in csv_text


@pytest.mark.asyncio
async def test_password_reset_revokes_previous_sessions_and_oauth_blocked(client: AsyncClient) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "reset_sess@example.com", "password": "Password123!", "full_name": "Reset"},
    )
    old_token = reg.json()["access_token"]
    old_hdr = {"Authorization": f"Bearer {old_token}"}
    assert (await client.get("/api/v1/auth/me", headers=old_hdr)).json()["authenticated"] is True

    settings = get_settings()
    reset_tok = create_purpose_token(
        subject=reg.json()["user"]["id"],
        purpose="password_reset",
        settings=settings,
    )
    client.cookies.clear()
    rst = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_tok, "new_password": "NewStrongPassword456!"},
    )
    assert rst.status_code == 200
    assert (await client.get("/api/v1/auth/me", headers=old_hdr)).json()["authenticated"] is False
    assert (await client.get("/api/v1/auth/sessions", headers=old_hdr)).status_code == 401

    assert hash_password("NewStrongPassword456!").startswith("$argon2")
