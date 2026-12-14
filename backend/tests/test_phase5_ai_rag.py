"""Phase 5 tests: Optional AI Assistant, explicit consent gate, semantic RAG chunking, and citations."""

from __future__ import annotations

import io
import json
from collections.abc import AsyncIterator

import pymupdf
import pytest
from httpx import AsyncClient
from PIL import Image, ImageDraw
from pptx import Presentation

from app.engines.ai_engine import LLMProvider, LLMResult, extract_document_pages_with_stats, hybrid_retrieval_score


class _FakeProvider(LLMProvider):
    name = "fake-llm"
    supports_semantic_embeddings = True

    async def generate(self, *, system_prompt: str, messages: list[dict[str, str]], temperature: float = 0.3) -> LLMResult:
        last_user = messages[-1]["content"]
        return LLMResult(
            text=f"Mocked response based on context ({len(last_user)} chars) [Page 2].",
            model="fake-model-1",
            prompt_tokens=42,
            completion_tokens=18,
        )

    async def generate_stream(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
    ) -> AsyncIterator[str]:
        yield "Streamed "
        yield "answer [Page 1]."

    async def embed(self, texts: list[str]) -> list[list[float]]:
        # 8-dim deterministic semantic stub distinguishing keywords clearly
        vecs: list[list[float]] = []
        for t in texts:
            low = t.lower()
            vecs.append(
                [
                    1.0 if "security" in low or "vulnerab" in low else 0.0,
                    1.0 if "revenue" in low or "q3" in low else 0.0,
                    1.0 if "slide" in low or "roadmap" in low else 0.0,
                    0.5,
                    0.1,
                    0.0,
                    0.0,
                    0.0,
                ]
            )
        return vecs


def _make_pptx_bytes() -> bytes:
    buf = io.BytesIO()
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Q4 Product Roadmap"
    slide.placeholders[1].text = "Launch hybrid vector RAG and OCR search."
    prs.save(buf)
    return buf.getvalue()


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


@pytest.mark.asyncio
async def test_smart_rag_semantic_embeddings_multidoc_streaming_and_history(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "smart_rag@example.com", "password": "Password123!", "full_name": "Smart RAG"},
    )
    hdr = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    await client.post("/api/v1/ai/consent", headers=hdr, json={"granted": True})

    fake = _FakeProvider()
    monkeypatch.setattr("app.api.v1.ai.resolve_ai_provider", lambda *_args, **_kwargs: fake)
    monkeypatch.setattr("app.api.v1.ai.resolve_embedding_provider", lambda *_args, **_kwargs: fake)

    up_pdf = await client.post(
        "/api/v1/jobs/upload",
        headers=hdr,
        files={"files": ("brief.pdf", _make_multipage_pdf(), "application/pdf")},
    )
    up_ppt = await client.post(
        "/api/v1/jobs/upload",
        headers=hdr,
        files={
            "files": (
                "roadmap.pptx",
                _make_pptx_bytes(),
                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            )
        },
    )
    pdf_id = up_pdf.json()[0]["id"]
    ppt_id = up_ppt.json()[0]["id"]

    idx_pdf = await client.post("/api/v1/ai/index-document", headers=hdr, json={"file_id": pdf_id})
    idx_ppt = await client.post("/api/v1/ai/index-document", headers=hdr, json={"file_id": ppt_id})
    assert idx_pdf.status_code == 200
    assert idx_pdf.json()["embedding_mode"] == "fake-llm-semantic"
    assert idx_ppt.status_code == 200
    assert idx_ppt.json()["chunks_indexed"] >= 1

    # Multi-doc SSE streaming turn
    stream_resp = await client.post(
        "/api/v1/ai/rag/chat/stream",
        headers=hdr,
        json={
            "file_ids": [pdf_id, ppt_id],
            "question": "Summarize the roadmap and revenue targets.",
        },
    )
    assert stream_resp.status_code == 200
    body_text = stream_resp.text
    assert "event: meta" in body_text
    assert "event: delta" in body_text
    assert "event: done" in body_text

    done_line = [ln for ln in body_text.splitlines() if '"answer":' in ln][-1]
    done_payload = json.loads(done_line.removeprefix("data: ").strip())
    assert done_payload["answer"] == "Streamed answer [Page 1]."
    assert done_payload["retrieval_mode"] == "hybrid-fake-llm"
    cited_files = {c["filename"] for c in done_payload["citations"]}
    assert cited_files & {"brief.pdf", "roadmap.pptx"}

    conv_id = done_payload["conversation_id"]
    history_resp = await client.get(f"/api/v1/ai/conversations/{conv_id}", headers=hdr)
    assert history_resp.status_code == 200
    msgs = history_resp.json()["messages"]
    assert len(msgs) == 2
    assert msgs[1]["content"] == "Streamed answer [Page 1]."

    del_resp = await client.delete(f"/api/v1/ai/conversations/{conv_id}", headers=hdr)
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True


def test_scanned_pdf_ocr_fallback_and_hybrid_scoring(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Create an image-only PDF page (empty text layer) and stub run_ocr_on_image
    img = Image.new("RGB", (400, 120), "white")
    draw = ImageDraw.Draw(img)
    draw.text((20, 40), "CONFIDENTIAL INVOICE 2026", fill="black")
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")

    pdf_doc = pymupdf.open()
    page = pdf_doc.new_page(width=400, height=120)
    page.insert_image(pymupdf.Rect(0, 0, 400, 120), stream=img_buf.getvalue())
    scanned_pdf = tmp_path / "scanned.pdf"
    pdf_doc.save(str(scanned_pdf))
    pdf_doc.close()

    monkeypatch.setattr(
        "app.engines.ai_engine.run_ocr_on_image",
        lambda _im: ("CONFIDENTIAL INVOICE 2026 TOTAL $950", [], "rapidocr-onnxruntime"),
    )
    pages, ocr_pages = extract_document_pages_with_stats(scanned_pdf, ocr_fallback=True)
    assert ocr_pages == 1
    assert "CONFIDENTIAL INVOICE 2026" in pages[0][1]

    # Hybrid scoring prioritizes exact keyword match even if vector dims differ
    score_hit = hybrid_retrieval_score("invoice 2026", [], "Confidential invoice 2026 total", [])
    score_miss = hybrid_retrieval_score("invoice 2026", [], "Unrelated weather forecast", [])
    assert score_hit > score_miss
