"""Phase 5 tests: Optional AI Assistant, explicit consent gate, semantic RAG chunking, and citations."""

from __future__ import annotations

import pymupdf
import pytest
from httpx import AsyncClient

from app.engines.ai_engine import LLMProvider, LLMResult


class _FakeProvider(LLMProvider):
    name = "fake-llm"

    async def generate(self, *, system_prompt: str, messages: list[dict[str, str]], temperature: float = 0.3) -> LLMResult:
        last_user = messages[-1]["content"]
        return LLMResult(
            text=f"Mocked response based on context ({len(last_user)} chars) [Page 2].",
            model="fake-model-1",
            prompt_tokens=42,
            completion_tokens=18,
        )


def _make_multipage_pdf() -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "Quarterly Revenue Summary: Total Q3 revenue reached $4.2 million across enterprise accounts.", fontsize=12)
    p2 = doc.new_page()
    p2.insert_text((72, 72), "Security Audit Findings: All penetration tests passed with zero critical vulnerabilities.", fontsize=12)
    return doc.tobytes()


@pytest.mark.asyncio
async def test_ai_consent_gate_and_unconfigured_graceful_handling(client: AsyncClient) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "ai_user@example.com", "password": "Password123!", "full_name": "AI User"},
    )
    hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    status = await client.get("/api/v1/ai/status", headers=hdr)
    assert status.status_code == 200
    assert status.json()["user_consent_granted"] is False
    assert status.json()["configured_providers"] == []

    # Consent gate rejects before granting consent
    no_consent = await client.post(
        "/api/v1/ai/assist",
        headers=hdr,
        json={"task": "summarize", "content": "Confidential text"},
    )
    assert no_consent.status_code == 403
    assert no_consent.json()["error"]["code"] == "AI_CONSENT_REQUIRED"

    # Grant consent -> unconfigured provider cleanly returns 503 AI_NOT_CONFIGURED
    consent_resp = await client.post("/api/v1/ai/consent", headers=hdr, json={"granted": True})
    assert consent_resp.json()["ai_consent_granted"] is True

    no_key = await client.post(
        "/api/v1/ai/assist",
        headers=hdr,
        json={"task": "summarize", "content": "Hello world"},
    )
    assert no_key.status_code == 503
    assert no_key.json()["error"]["code"] == "AI_NOT_CONFIGURED"


@pytest.mark.asyncio
async def test_rag_chunking_citations_and_writing_tasks(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "rag_user@example.com", "password": "Password123!", "full_name": "RAG"},
    )
    hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    await client.post("/api/v1/ai/consent", headers=hdr, json={"granted": True})

    # Upload 2-page PDF and index chunks locally
    up = await client.post(
        "/api/v1/jobs/upload",
        headers=hdr,
        files={"files": ("brief.pdf", _make_multipage_pdf(), "application/pdf")},
    )
    file_id = up.json()[0]["id"]

    idx = await client.post("/api/v1/ai/index-document", headers=hdr, json={"file_id": file_id})
    assert idx.status_code == 200
    assert idx.json()["pages"] == 2
    assert idx.json()["chunks_indexed"] >= 2

    # Stub external LLM provider for deterministic RAG verification
    monkeypatch.setattr("app.api.v1.ai.resolve_ai_provider", lambda *_args, **_kwargs: _FakeProvider())

    rag = await client.post(
        "/api/v1/ai/rag/chat",
        headers=hdr,
        json={"file_id": file_id, "question": "What were the security audit findings and vulnerabilities?"},
    )
    assert rag.status_code == 200
    body = rag.json()
    assert body["conversation_id"]
    assert body["citations"][0]["page"] == 2

    convs = await client.get("/api/v1/ai/conversations", headers=hdr)
    assert len(convs.json()) == 1

    # Assist tasks
    for task in ("summarize", "grammar", "rewrite", "email_writer", "meeting_notes", "translate", "resume_analyzer", "cover_letter", "spreadsheet_insights", "keywords", "classify"):
        res = await client.post(
            "/api/v1/ai/assist",
            headers=hdr,
            json={"task": task, "content": "Sample office content", "file_id": file_id},
        )
        assert res.status_code == 200
        assert res.json()["task"] == task
