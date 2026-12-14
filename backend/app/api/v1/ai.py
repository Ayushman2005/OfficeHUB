"""Optional AI-powered Office Assistant & RAG document chat router with strict consent gating."""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_user
from app.core.config import Settings, get_settings
from app.core.database import get_db, get_session_factory, utcnow
from app.core.exceptions import ExternalProviderConsentError, NotFoundError, OfficeHubError, ValidationError
from app.core.logging import get_logger
from app.core.rate_limit import limiter
from app.engines.ai_engine import (
    TASK_SYSTEM_PROMPTS,
    extract_document_pages,
    extract_document_pages_with_stats,
    hybrid_retrieval_score,
    local_hash_embedding,
    resolve_ai_provider,
    resolve_embedding_provider,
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
    provider: str | None = None
    ocr_fallback: bool = True


class RagChatRequest(BaseModel):
    file_id: uuid.UUID | None = None
    file_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    conversation_id: uuid.UUID | None = None
    question: str = Field(min_length=1, max_length=4000)
    provider: str | None = None
    consent_confirmed: bool = False
    top_k: int = Field(default=6, ge=1, le=12)


class WritingTaskRequest(BaseModel):
    task: str = Field(min_length=2, max_length=48)
    content: str = Field(default="", max_length=32000)
    file_id: uuid.UUID | None = None
    options: dict[str, Any] = Field(default_factory=dict)
    provider: str | None = None
    consent_confirmed: bool = False


async def _has_stored_consent(db: AsyncSession, user: User) -> bool:
    prefs = (await db.execute(select(UserPreferences).where(UserPreferences.user_id == user.id))).scalar_one_or_none()
    return bool(prefs and prefs.ai_consent_granted)


async def _ensure_consent(db: AsyncSession, user: User, explicit_flag: bool) -> None:
    if explicit_flag or await _has_stored_consent(db, user):
        return
    raise ExternalProviderConsentError(
        "Explicit user consent is required before sending document contents to an external AI provider."
    )


def _sse_event(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.get("/status")
async def ai_status(
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    consent_granted = await _has_stored_consent(db, user)
    emb_provider = resolve_embedding_provider(None, settings)
    return {
        "enabled": settings.AI_MODULE_ENABLED,
        "configured_providers": settings.configured_ai_providers(),
        "default_provider": settings.DEFAULT_AI_PROVIDER,
        "user_consent_granted": consent_granted,
        "semantic_embeddings_available": emb_provider is not None,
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
    """Chunk an uploaded document (with OCR fallback) into semantic page-indexed vectors."""
    await JobCoordinator().ensure_tool_allowed(db, "ai-assistant", is_guest=False)
    storage = StorageService(settings)
    rec = await storage.get_owned_file(db, payload.file_id, user_id=user.id)
    path = storage.resolve_path(rec.stored_path)

    def _extract():
        pages, ocr_pages = extract_document_pages_with_stats(path, ocr_fallback=payload.ocr_fallback)
        chunks = semantic_chunk_pages(pages)
        return pages, ocr_pages, chunks

    pages, ocr_pages, chunks = await asyncio.to_thread(_extract)
    if not chunks:
        raise ValidationError("No extractable text found in document for indexing.")

    # Only call external semantic embedding APIs if explicit user consent is granted.
    consent_ok = await _has_stored_consent(db, user)
    emb_provider = resolve_embedding_provider(payload.provider, settings) if consent_ok else None
    embedding_mode = "local-hash"
    vectors: list[list[float]]
    if emb_provider is not None:
        texts = [ch["content"] for ch in chunks]
        vectors = await emb_provider.embed(texts)
        if vectors and len(vectors[0]) != 256:
            embedding_mode = f"{emb_provider.name}-semantic"
    else:
        vectors = await asyncio.to_thread(lambda: [local_hash_embedding(ch["content"]) for ch in chunks])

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
    return {
        "file_id": str(rec.id),
        "filename": rec.original_filename,
        "pages": len(pages),
        "chunks_indexed": len(chunks),
        "ocr_pages": ocr_pages,
        "embedding_mode": embedding_mode,
    }


async def _prepare_rag_turn(
    payload: RagChatRequest,
    user: User,
    db: AsyncSession,
    settings: Settings,
) -> tuple[Any, AIConversation, list[dict[str, str]], list[dict[str, Any]], str]:
    """Validate consent/ownership, retrieve hybrid-scored multi-doc citations, and build prompt."""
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
        primary_file = payload.file_id or (payload.file_ids[0] if payload.file_ids else None)
        conv = AIConversation(
            user_id=user.id,
            title=payload.question[:80],
            provider=provider.name,
            model=getattr(provider, "model", ""),
            source_file_id=primary_file,
            consent_confirmed=True,
        )
        db.add(conv)
        await db.flush()

    requested_ids: list[uuid.UUID] = []
    for fid in [*payload.file_ids, *([payload.file_id] if payload.file_id else [])]:
        if fid not in requested_ids:
            requested_ids.append(fid)
    if not requested_ids and conv.source_file_id:
        requested_ids.append(conv.source_file_id)

    citations: list[dict[str, Any]] = []
    context_block = ""
    retrieval_mode = "hybrid-local"

    if requested_ids:
        storage = StorageService(settings)
        file_names: dict[uuid.UUID, str] = {}
        for fid in requested_ids:
            owned = await storage.get_owned_file(db, fid, user_id=user.id)
            file_names[fid] = owned.original_filename

        chunks = (
            await db.execute(select(DocumentChunk).where(DocumentChunk.file_id.in_(requested_ids)))
        ).scalars().all()

        if chunks:
            sample_dim = len(chunks[0].embedding_vector or [])
            q_vec: list[float]
            if sample_dim != 256:
                emb_provider = (
                    provider
                    if getattr(provider, "supports_semantic_embeddings", False)
                    else resolve_embedding_provider(payload.provider, settings)
                )
                if emb_provider is not None:
                    cand = (await emb_provider.embed([payload.question]))[0]
                    q_vec = cand if len(cand) == sample_dim else []
                    if q_vec:
                        retrieval_mode = f"hybrid-{emb_provider.name}"
                else:
                    q_vec = []
            else:
                q_vec = (await provider.embed([payload.question]))[0]
                if len(q_vec) != sample_dim:
                    q_vec = local_hash_embedding(payload.question)

            scored = [
                (hybrid_retrieval_score(payload.question, q_vec, ch.content, ch.embedding_vector), ch)
                for ch in chunks
            ]
            scored.sort(key=lambda item: item[0], reverse=True)
            top = scored[: payload.top_k]

            multi_doc = len(requested_ids) > 1
            excerpts = []
            for score, ch in top:
                fname = file_names.get(ch.file_id, "Document")
                header = f"[{fname} | Page {ch.page_number} | Chunk {ch.chunk_index}]" if multi_doc else f"[Page {ch.page_number} | Chunk {ch.chunk_index}]"
                excerpts.append(f"{header}\n{ch.content}")
                citations.append(
                    {
                        "file_id": str(ch.file_id),
                        "filename": fname,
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
        "Answer accurately using the provided excerpts and cite sources inline as [Page X] or [Filename | Page X]."
        if truncated_context
        else payload.question
    )
    llm_messages.append({"role": "user", "content": user_prompt})
    return provider, conv, llm_messages, citations, retrieval_mode


@router.post("/rag/chat")
@limiter.limit("30/minute")
async def rag_document_chat(
    request: Request,
    payload: RagChatRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    provider, conv, llm_messages, citations, retrieval_mode = await _prepare_rag_turn(payload, user, db, settings)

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
    conv.updated_at = utcnow()
    await db.commit()

    return {
        "conversation_id": str(conv.id),
        "answer": result.text,
        "citations": citations,
        "provider": provider.name,
        "model": result.model,
        "retrieval_mode": retrieval_mode,
    }


@router.post("/rag/chat/stream")
@limiter.limit("30/minute")
async def rag_document_chat_stream(
    request: Request,
    payload: RagChatRequest,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    provider, conv, llm_messages, citations, retrieval_mode = await _prepare_rag_turn(payload, user, db, settings)
    conv_id = conv.id
    conv_id_str = str(conv_id)
    model_name = getattr(provider, "model", "")
    # Commit newly created conversation before streaming response starts.
    await db.commit()

    async def _event_stream():
        yield _sse_event(
            "meta",
            {
                "conversation_id": conv_id_str,
                "citations": citations,
                "provider": provider.name,
                "model": model_name,
                "retrieval_mode": retrieval_mode,
            },
        )
        full_chunks: list[str] = []
        try:
            async for piece in provider.generate_stream(
                system_prompt="You are OfficeHub AI Assistant. Cite exact source pages like [Page 2] whenever answering from document context.",
                messages=llm_messages,
            ):
                full_chunks.append(piece)
                yield _sse_event("delta", {"text": piece})
        except Exception as exc:
            logger.warning("AI provider RAG stream failed", extra={"extra_data": {"provider": provider.name, "error": str(exc)[:200]}})
            yield _sse_event("error", {"message": "External AI provider stream failed or timed out."})
            return

        answer_text = "".join(full_chunks).strip()
        try:
            factory = get_session_factory()
            async with factory() as save_db:
                save_db.add(AIMessage(conversation_id=conv_id, role="user", content=payload.question))
                save_db.add(
                    AIMessage(
                        conversation_id=conv_id,
                        role="assistant",
                        content=answer_text,
                        citations_json=citations,
                    )
                )
                conv_row = (await save_db.execute(select(AIConversation).where(AIConversation.id == conv_id))).scalar_one_or_none()
                if conv_row:
                    conv_row.updated_at = utcnow()
                await save_db.commit()
        except Exception as exc:
            logger.warning("Failed persisting streamed RAG turn", extra={"extra_data": {"error": str(exc)[:180]}})

        yield _sse_event(
            "done",
            {
                "conversation_id": conv_id_str,
                "answer": answer_text,
                "citations": citations,
                "provider": provider.name,
                "model": model_name,
                "retrieval_mode": retrieval_mode,
            },
        )

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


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
            "source_file_id": str(c.source_file_id) if c.source_file_id else None,
            "created_at": c.created_at.isoformat(),
            "updated_at": c.updated_at.isoformat(),
        }
        for c in rows
    ]


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conv = (
        await db.execute(
            select(AIConversation).where(AIConversation.id == conversation_id, AIConversation.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not conv:
        raise NotFoundError("Conversation not found.")
    msgs = (
        await db.execute(
            select(AIMessage).where(AIMessage.conversation_id == conv.id).order_by(AIMessage.created_at.asc())
        )
    ).scalars().all()
    return {
        "id": str(conv.id),
        "title": conv.title,
        "provider": conv.provider,
        "model": conv.model,
        "source_file_id": str(conv.source_file_id) if conv.source_file_id else None,
        "messages": [
            {
                "id": str(m.id),
                "role": m.role,
                "content": m.content,
                "citations": m.citations_json or [],
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ],
    }


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: uuid.UUID,
    user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    conv = (
        await db.execute(
            select(AIConversation).where(AIConversation.id == conversation_id, AIConversation.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not conv:
        raise NotFoundError("Conversation not found.")
    await db.delete(conv)
    await db.commit()
    return {"deleted": True}
