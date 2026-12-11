"""Phase 1 tests: health, catalog, auth lifecycle, security validation, and TTL cleanup."""

from __future__ import annotations

import zipfile
from datetime import timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import get_session_factory, utcnow
from app.core.exceptions import FileTooLargeError, UnsupportedFormatError, ValidationError
from app.models.files import UploadedFile
from app.services.storage_service import StorageService
from app.utils.file_security import safe_join, sanitize_filename, validate_uploaded_bytes, validate_zip_archive


@pytest.mark.asyncio
async def test_health_capabilities_and_catalog(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/system/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    cap = await client.get("/api/v1/system/capabilities")
    assert cap.status_code == 200
    assert "ffmpeg_available" in cap.json()
    assert "ocr_engine" in cap.json()

    tools = await client.get("/api/v1/system/tools")
    assert tools.status_code == 200
    slugs = {t["slug"] for t in tools.json()["tools"]}
    assert {"pdf-merge", "image-compress", "spreadsheet-studio", "media-extract-audio", "ai-assistant"} <= slugs

    rec = await client.get("/api/v1/system/recommend", params={"filename": "report.pdf"})
    assert rec.status_code == 200
    assert any(item["slug"] == "pdf-compress" for item in rec.json()["recommended"])


@pytest.mark.asyncio
async def test_auth_full_lifecycle_and_isolation(client: AsyncClient) -> None:
    # Register user A
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "StrongPassword123!", "full_name": "Alice"},
    )
    assert reg.status_code == 201
    data = reg.json()
    assert data["user"]["email"] == "alice@example.com"
    verify_token = data["verification_token_preview"]
    assert verify_token

    # Verify email
    v_resp = await client.post("/api/v1/auth/verify-email", json={"token": verify_token})
    assert v_resp.status_code == 200
    assert v_resp.json()["verified"] is True

    # Refresh token via HTTP-only cookie
    ref_resp = await client.post("/api/v1/auth/refresh")
    assert ref_resp.status_code == 200
    alice_token = ref_resp.json()["access_token"]

    # Sessions list & me
    me_resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {alice_token}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["authenticated"] is True

    sess_resp = await client.get("/api/v1/auth/sessions", headers={"Authorization": f"Bearer {alice_token}"})
    assert sess_resp.status_code == 200
    assert len(sess_resp.json()) >= 1

    # Upload a file as Alice
    up_resp = await client.post(
        "/api/v1/jobs/upload",
        headers={"Authorization": f"Bearer {alice_token}"},
        files={"files": ("hello.txt", b"Hello OfficeHub!", "text/plain")},
    )
    assert up_resp.status_code == 200
    file_id = up_resp.json()[0]["id"]

    # Register Bob and verify Bob CANNOT download Alice's file
    reg_bob = await client.post(
        "/api/v1/auth/register",
        json={"email": "bob@example.com", "password": "StrongPassword123!", "full_name": "Bob"},
    )
    assert reg_bob.status_code == 201
    bob_token = reg_bob.json()["access_token"]

    forbidden = await client.get(
        f"/api/v1/jobs/files/{file_id}/download",
        headers={"Authorization": f"Bearer {bob_token}"},
    )
    assert forbidden.status_code == 403

    # Alice can download her own file
    ok_dl = await client.get(
        f"/api/v1/jobs/files/{file_id}/download",
        headers={"Authorization": f"Bearer {alice_token}"},
    )
    assert ok_dl.status_code == 200
    assert ok_dl.content == b"Hello OfficeHub!"

    # Forgot & reset password for Alice
    fp = await client.post("/api/v1/auth/forgot-password", json={"email": "alice@example.com"})
    assert fp.status_code == 200
    reset_tok = fp.json()["reset_token_preview"]
    rp = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": reset_tok, "new_password": "NewStrongPassword456!"},
    )
    assert rp.status_code == 200

    # Login with new password
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "NewStrongPassword456!"},
    )
    assert login_resp.status_code == 200
    new_alice_token = login_resp.json()["access_token"]

    # Delete Alice account
    del_resp = await client.delete(
        "/api/v1/auth/account",
        headers={"Authorization": f"Bearer {new_alice_token}"},
    )
    assert del_resp.status_code == 200


@pytest.mark.asyncio
async def test_file_security_guards_and_reaper(client: AsyncClient, tmp_path: Path) -> None:
    # Filename sanitization & traversal block
    assert sanitize_filename("../../etc/passwd\x00.txt") == "passwd.txt"
    with pytest.raises(ValidationError):
        safe_join(tmp_path, "..", "..", "outside.txt")

    # Executable spoofing blocked
    with pytest.raises(UnsupportedFormatError):
        validate_uploaded_bytes(b"MZ\x90\x00fake-exe-payload", "photo.jpg")

    # Oversized rejection
    with pytest.raises(FileTooLargeError):
        validate_uploaded_bytes(b"A" * (6 * 1024 * 1024), "big.txt", max_bytes=5 * 1024 * 1024)

    # Zip-slip detection
    bad_zip = tmp_path / "slip.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../evil.txt", "pwned")
    with pytest.raises(ValidationError):
        validate_zip_archive(bad_zip)

    # ZIP bomb ratio detection
    bomb_zip = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("zeros.txt", b"0" * (2 * 1024 * 1024))
    with pytest.raises(ValidationError):
        validate_zip_archive(bomb_zip, max_ratio=10)

    # Guest upload + TTL expiry cleanup
    up = await client.post(
        "/api/v1/jobs/upload",
        files={"files": ("temp.txt", b"ephemeral content", "text/plain")},
    )
    assert up.status_code == 200
    fid = up.json()[0]["id"]

    factory = get_session_factory()
    async with factory() as db:
        import uuid

        rec = (await db.execute(select(UploadedFile).where(UploadedFile.id == uuid.UUID(fid)))).scalar_one()
        rec.expires_at = utcnow() - timedelta(minutes=5)
        await db.commit()
        cleaned = await StorageService().cleanup_expired(db)
        assert cleaned >= 1

    # Expired file cannot be downloaded
    dl = await client.get(f"/api/v1/jobs/files/{fid}/download")
    assert dl.status_code == 404
