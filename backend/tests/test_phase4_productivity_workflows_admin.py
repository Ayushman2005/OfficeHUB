"""Phase 4 tests: Productivity workspace CRUD, multi-step workflow chaining, and Admin RBAC/privacy."""

from __future__ import annotations

import io

import pymupdf
import pytest
from httpx import AsyncClient
from pypdf import PdfReader


def _sample_pdf() -> bytes:
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 72), "Workflow Pipeline Input Document", fontsize=14)
    return doc.tobytes()


@pytest.mark.asyncio
async def test_productivity_workspace_and_user_isolation(client: AsyncClient) -> None:
    # Unauthenticated access rejected
    unauth = await client.get("/api/v1/productivity/tasks")
    assert unauth.status_code == 401

    reg_a = await client.post(
        "/api/v1/auth/register",
        json={"email": "prod_a@example.com", "password": "Password123!", "full_name": "Prod A"},
    )
    tok_a = reg_a.json()["access_token"]
    hdr_a = {"Authorization": f"Bearer {tok_a}"}

    reg_b = await client.post(
        "/api/v1/auth/register",
        json={"email": "prod_b@example.com", "password": "Password123!", "full_name": "Prod B"},
    )
    tok_b = reg_b.json()["access_token"]
    hdr_b = {"Authorization": f"Bearer {tok_b}"}

    # Notes & Sticky Notes
    n = await client.post(
        "/api/v1/productivity/notes",
        headers=hdr_a,
        json={"title": "Sprint Note", "content": "Ship Phase 4", "kind": "sticky", "color": "amber"},
    )
    assert n.status_code == 201
    note_id = n.json()["id"]
    assert len((await client.get("/api/v1/productivity/notes", headers=hdr_a)).json()) == 1

    # Bob cannot delete Alice's note
    assert (await client.delete(f"/api/v1/productivity/notes/{note_id}", headers=hdr_b)).status_code == 404

    # Tasks & Planner
    t = await client.post(
        "/api/v1/productivity/tasks",
        headers=hdr_a,
        json={"title": "Review PR", "priority": "high", "planner_date": "2026-12-09", "planner_slot": "10:00 AM"},
    )
    assert t.status_code == 201
    task_id = t.json()["id"]
    assert (await client.patch(f"/api/v1/productivity/tasks/{task_id}", headers=hdr_a, json={"status": "done"})).status_code == 200

    # Expenses
    e1 = await client.post(
        "/api/v1/productivity/expenses",
        headers=hdr_a,
        json={"title": "Cloud Hosting", "category": "Infra", "amount": 49.5, "expense_date": "2026-12-08"},
    )
    assert e1.status_code == 201
    exp_summary = (await client.get("/api/v1/productivity/expenses", headers=hdr_a)).json()
    assert exp_summary["total"] == 49.5

    # Feedback
    fb = await client.post(
        "/api/v1/productivity/feedback",
        headers=hdr_a,
        json={"category": "feature", "tool_slug": "pdf-merge", "rating": 5, "message": "Super fast merge!"},
    )
    assert fb.status_code == 201


@pytest.mark.asyncio
async def test_multi_step_workflow_chaining(client: AsyncClient) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "wf_user@example.com", "password": "Password123!", "full_name": "WF"},
    )
    hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Upload PDF
    up = await client.post(
        "/api/v1/jobs/upload",
        headers=hdr,
        files={"files": ("doc.pdf", _sample_pdf(), "application/pdf")},
    )
    assert up.status_code == 200
    fid = up.json()[0]["id"]

    # Create saved workflow: Compress -> Watermark -> Password Protect
    wf = await client.post(
        "/api/v1/workflows/",
        headers=hdr,
        json={
            "name": "Secure PDF Release",
            "description": "Compress, stamp watermark, and encrypt",
            "steps": [
                {"tool_slug": "pdf-compress", "parameters": {"level": "medium"}},
                {"tool_slug": "pdf-watermark", "parameters": {"text": "INTERNAL", "opacity": 0.2}},
                {"tool_slug": "pdf-protect", "parameters": {"password": "wfpass99"}},
            ],
        },
    )
    assert wf.status_code == 201
    wf_id = wf.json()["id"]

    # Execute saved workflow
    run_res = await client.post(
        f"/api/v1/workflows/{wf_id}/run",
        headers=hdr,
        json={"file_ids": [fid]},
    )
    assert run_res.status_code == 200
    job = run_res.json()
    assert job["status"] == "completed"
    assert job["result_metadata"]["workflow_steps_executed"] == ["pdf-compress", "pdf-watermark", "pdf-protect"]

    # Download output and verify final encryption step took effect
    out_id = job["output_file_ids"][0]
    dl = await client.get(f"/api/v1/jobs/files/{out_id}/download", headers=hdr)
    assert dl.status_code == 200
    reader = PdfReader(io.BytesIO(dl.content))
    assert reader.is_encrypted is True

    # Verify run_count incremented
    listed = (await client.get("/api/v1/workflows/", headers=hdr)).json()
    assert listed[0]["run_count"] == 1


@pytest.mark.asyncio
async def test_admin_rbac_tool_toggles_and_telemetry(client: AsyncClient) -> None:
    # Non-admin user blocked
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "regular@example.com", "password": "Password123!", "full_name": "Reg"},
    )
    user_hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    assert (await client.get("/api/v1/admin/overview", headers=user_hdr)).status_code == 403

    # Login as bootstrapped admin
    adm_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@test.dev", "password": "AdminTest123!"},
    )
    assert adm_login.status_code == 200
    adm_hdr = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}

    ov = await client.get("/api/v1/admin/overview", headers=adm_hdr)
    assert ov.status_code == 200
    assert ov.json()["total_users"] >= 2

    # Disable pdf-repair and verify execution is blocked
    dis = await client.patch("/api/v1/admin/tools/pdf-repair", headers=adm_hdr, json={"is_enabled": False})
    assert dis.status_code == 200
    blocked = await client.post("/api/v1/pdf/run/pdf-repair", headers=user_hdr, json={"file_ids": []})
    assert blocked.status_code == 403

    # Re-enable
    await client.patch("/api/v1/admin/tools/pdf-repair", headers=adm_hdr, json={"is_enabled": True})
    assert (await client.get("/api/v1/admin/logs", headers=adm_hdr)).status_code == 200
