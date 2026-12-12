"""Optional AI-powered Office Assistant & RAG document chat router with strict consent gating."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_user
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import ExternalProviderConsentError, NotFoundError, OfficeHubError, ValidationError
from app.core.logging import get_logger
from app.core.rate_limit import limiter
from app.engines.ai_engine import (
    TASK_SYSTEM_PROMPTS,
    cosine_similarity,
    extract_document_pages,
    local_hash_embedding,
    resolve_ai_provider,
    semantic_chunk_pages,
)
from app.models.ai import AIConversation, AIMessage, DocumentChunk
from app.models.user import User, UserPreferences
from app.services.job_service import JobCoordinator
from app.services.storage_service import StorageService

logger = get_logger("officehub.ai")

router = APIRouter(prefix="/ai", tags=["AI Office Assistant"])


class ConsentRequest(BaseModel):
    granted: bool


class IndexDocumentRequest(BaseModel):
    file_id: uuid.UUID


class RagChatRequest(BaseModel):
    file_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    question: str = Field(min_length=1, max_length=4000)
    provider: str | None = None
    consent_confirmed: bool = False
    top_k: int = Field(default=5, ge=1, le=12)


class WritingTaskRequest(BaseModel):
    task: str = Field(min_length=2, max_length=48)
    content: str = Field(default="", max_length=32000)
    file_id: uuid.UUID | None = None
    options: dict[str, Any] = Field(default_factory=dict)
    provider: str | None = None
    consent_confirmed: bool = False


async def _ensure_consent(db: AsyncSession, user: User, explicit_flag: bool) -> None:
    if explicit_flag:
        return
    prefs = (await db.execute(select(UserPreferences).where(UserPreferences.user_id == user.id))).scalar_one_or_none()
    if prefs and prefs.ai_consent_granted:
        return
    raise ExternalProviderConsentError(
        "Explicit user consent is required before sending document contents to an external AI provider."
    )


@router.get("/status")
async def ai_status(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    prefs = (await db.execute(select(UserPreferences).where(UserPreferences.user_id == user.id))).scalar_one_or_none()
    return {
        "enabled": settings.AI_MODULE_ENABLED,
        "configured_providers": settings.configured_ai_providers(),
        "default_provider": settings.DEFAULT_AI_PROVIDER,
        "user_consent_granted": bool(prefs and prefs.ai_consent_granted),
    }


@router.post("/consent")
async def update_ai_consent(
    payload: ConsentRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    prefs = (await db.execute(select(UserPreferences).where(UserPreferences.user_id == user.id))).scalar_one_or_none()
    if prefs is None:
        prefs = UserPreferences(user_id=user.id, ai_consent_granted=payload.granted)
        db.add(prefs)
    else:
        prefs.ai_consent_granted = payload.granted
    await db.commit()
    return {"ai_consent_granted": prefs.ai_consent_granted}


@router.post("/index-document")
async def index_document_for_rag(
    payload: IndexDocumentRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Chunk an uploaded document into semantic page-indexed vectors locally."""
    await JobCoordinator().ensure_tool_allowed(db, "ai-assistant", is_guest=False)
    storage = StorageService(settings)
    rec = await storage.get_owned_file(db, payload.file_id, user_id=user.id)
    path = storage.resolve_path(rec.stored_path)

    def _prepare_chunks():
        pages = extract_document_pages(path)
        chunks = semantic_chunk_pages(pages)
        vectors = [local_hash_embedding(ch["content"]) for ch in chunks]
        return pages, chunks, vectors

    pages, chunks, vectors = await asyncio.to_thread(_prepare_chunks)
    if not chunks:
        raise ValidationError("No extractable text found in document for indexing.")

    await db.execute(delete(DocumentChunk).where(DocumentChunk.file_id == rec.id))
    for ch, vec in zip(chunks, vectors, strict=True):
        db.add(
            DocumentChunk(
                file_id=rec.id,
                page_number=ch["page_number"],
                chunk_index=ch["chunk_index"],
                content=ch["content"],
                embedding_vector=vec,
            )
        )
    await db.commit()
    return {"file_id": str(rec.id), "filename": rec.original_filename, "pages": len(pages), "chunks_indexed": len(chunks)}


@router.post("/rag/chat")
@limiter.limit("30/minute")
async def rag_document_chat(
    request: Request,
    payload: RagChatRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    await JobCoordinator().ensure_tool_allowed(db, "ai-assistant", is_guest=False)
    await _ensure_consent(db, user, payload.consent_confirmed)
    provider = resolve_ai_provider(payload.provider, settings)

    conv: AIConversation | None = None
    if payload.conversation_id:
        conv = (
            await db.execute(
                select(AIConversation).where(AIConversation.id == payload.conversation_id, AIConversation.user_id == user.id)
            )
        ).scalar_one_or_none()
        if not conv:
            raise NotFoundError("Conversation not found.")
    else:
        conv = AIConversation(
            user_id=user.id,
            title=payload.question[:80],
            provider=provider.name,
            model=getattr(provider, "model", ""),
            source_file_id=payload.file_id,
            consent_confirmed=True,
        )
        db.add(conv)
        await db.flush()

    target_file_id = payload.file_id or conv.source_file_id
    citations: list[dict[str, Any]] = []
    context_block = ""

    if target_file_id:
        await StorageService(settings).get_owned_file(db, target_file_id, user_id=user.id)
        chunks = (await db.execute(select(DocumentChunk).where(DocumentChunk.file_id == target_file_id))).scalars().all()
        if chunks:
            q_vec = (await provider.embed([payload.question]))[0]
            scored = [(cosine_similarity(q_vec, ch.embedding_vector), ch) for ch in chunks]
            scored.sort(key=lambda item: item[0], reverse=True)
            top = scored[: payload.top_k]
            excerpts = []
            for score, ch in top:
                excerpts.append(f"[Page {ch.page_number} | Chunk {ch.chunk_index}]\n{ch.content}")
                citations.append(
                    {
                        "page": ch.page_number,
                        "chunk_index": ch.chunk_index,
                        "score": round(score, 4),
                        "snippet": ch.content[:180],
                    }
                )
            context_block = "\n\n---\n\n".join(excerpts)

    recent_history = list(
        (
            await db.execute(
                select(AIMessage)
                .where(AIMessage.conversation_id == conv.id)
                .order_by(AIMessage.created_at.desc())
                .limit(10)
            )
        )
        .scalars()
        .all()
    )
    recent_history.reverse()
    llm_messages = [{"role": m.role, "content": m.content} for m in recent_history]

    truncated_context = context_block[:18000]
    user_prompt = (
        f"Context Excerpts:\n{truncated_context}\n\nQuestion: {payload.question}\n\n"
        "Answer accurately using the provided excerpts and cite sources inline as [Page X]."
        if truncated_context
        else payload.question
    )
    llm_messages.append({"role": "user", "content": user_prompt})

    try:
        result = await provider.generate(
            system_prompt="You are OfficeHub AI Assistant. Cite exact source pages like [Page 2] whenever answering from document context.",
            messages=llm_messages,
        )
    except OfficeHubError:
        raise
    except Exception as exc:
        logger.warning("AI provider RAG generation failed", extra={"extra_data": {"provider": provider.name, "error": str(exc)[:200]}})
        raise OfficeHubError("External AI provider request failed or timed out.", code="AI_PROVIDER_ERROR", status_code=502) from exc

    db.add(AIMessage(conversation_id=conv.id, role="user", content=payload.question))
    db.add(
        AIMessage(
            conversation_id=conv.id,
            role="assistant",
            content=result.text,
            citations_json=citations,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
        )
    )
    from app.core.database import utcnow

    conv.updated_at = utcnow()
    await db.commit()

    return {
        "conversation_id": str(conv.id),
        "answer": result.text,
        "citations": citations,
        "provider": provider.name,
        "model": result.model,
    }


@router.post("/assist")
@limiter.limit("30/minute")
async def ai_writing_and_analysis(
    request: Request,
    payload: WritingTaskRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    await JobCoordinator().ensure_tool_allowed(db, "ai-assistant", is_guest=False)
    if payload.task not in TASK_SYSTEM_PROMPTS:
        raise ValidationError(f"Unsupported AI task '{payload.task}'.")
    await _ensure_consent(db, user, payload.consent_confirmed)
    provider = resolve_ai_provider(payload.provider, settings)

    source_text = payload.content.strip()
    if payload.file_id:
        storage = StorageService(settings)
        rec = await storage.get_owned_file(db, payload.file_id, user_id=user.id)
        pages = await asyncio.to_thread(extract_document_pages, storage.resolve_path(rec.stored_path))
        doc_text = "\n\n".join(f"[Page {p}]\n{txt}" for p, txt in pages if txt)
        source_text = f"{source_text}\n\n{doc_text}".strip() if source_text else doc_text

    if not source_text:
        raise ValidationError("Provide text input or attach a document.")

    opts_str = ", ".join(f"{k}: {v}" for k, v in payload.options.items() if v)
    prompt = f"Options: {opts_str}\n\nInput:\n{source_text[:24000]}" if opts_str else source_text[:24000]
    try:
        res = await provider.generate(
            system_prompt=TASK_SYSTEM_PROMPTS[payload.task],
            messages=[{"role": "user", "content": prompt}],
        )
    except OfficeHubError:
        raise
    except Exception as exc:
        logger.warning("AI provider writing task failed", extra={"extra_data": {"provider": provider.name, "error": str(exc)[:200]}})
        raise OfficeHubError("External AI provider request failed or timed out.", code="AI_PROVIDER_ERROR", status_code=502) from exc
    return {"task": payload.task, "output": res.text, "provider": provider.name, "model": res.model}


@router.get("/conversations")
async def list_conversations(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(AIConversation).where(AIConversation.user_id == user.id).order_by(AIConversation.updated_at.desc()).limit(25)
        )
    ).scalars().all()
    return [
        {
            "id": str(c.id),
            "title": c.title,
            "provider": c.provider,
            "model": c.model,
            "created_at": c.created_at.isoformat(),
        }
        for c in rows
    ]
