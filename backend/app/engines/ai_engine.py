"""Optional multi-provider AI engine with semantic chunking, vector search, page citations, and prompt builders."""

from __future__ import annotations

import hashlib
import io
import re
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import docx
import numpy as np
import pymupdf
from PIL import Image
from pptx import Presentation

from app.core.config import Settings, get_settings
from app.core.exceptions import CorruptedFileError, OfficeHubError, ValidationError
from app.core.logging import get_logger
from app.engines.common import run_ocr_on_image
from app.engines.spreadsheet_engine import inspect_spreadsheet

logger = get_logger("officehub.ai_engine")


@dataclass
class LLMResult:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class LLMProvider(ABC):
    """Abstract base class for pluggable external LLM providers."""

    name: str
    supports_semantic_embeddings: bool = False

    @abstractmethod
    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
    ) -> LLMResult:
        raise NotImplementedError

    async def generate_stream(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
    ) -> AsyncIterator[str]:
        """Stream assistant text chunks; falls back cleanly to single non-streaming turn."""
        res = await self.generate(system_prompt=system_prompt, messages=messages, temperature=temperature)
        if res.text:
            yield res.text

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Default lightweight local hashed-trigram embedding when provider lacks an embedding endpoint."""
        return [local_hash_embedding(t) for t in texts]


def local_hash_embedding(text: str, dim: int = 256) -> list[float]:
    """Deterministic L2-normalized character trigram + token hash vector for fast local RAG fallback."""
    vec = np.zeros(dim, dtype=np.float32)
    cleaned = re.sub(r"\s+", " ", text.lower()).strip()
    for tok in cleaned.split():
        idx = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).hexdigest(), 16) % dim
        vec[idx] += 2.0
    for i in range(max(0, len(cleaned) - 2)):
        tri = cleaned[i : i + 3]
        idx = int(hashlib.blake2b(tri.encode("utf-8"), digest_size=4).hexdigest(), 16) % dim
        vec[idx] += 1.0
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec.tolist()


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0:
        return 0.0
    return float(np.dot(va, vb) / denom)


_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


def lexical_overlap_score(query: str, text: str) -> float:
    """Compute normalized token overlap score between query and document chunk."""
    q_tokens = set(_TOKEN_RE.findall(query.lower()))
    if not q_tokens:
        return 0.0
    t_tokens = set(_TOKEN_RE.findall(text.lower()))
    if not t_tokens:
        return 0.0
    hits = len(q_tokens & t_tokens)
    return hits / len(q_tokens)


def hybrid_retrieval_score(
    query: str,
    query_vec: list[float],
    chunk_text: str,
    chunk_vec: list[float],
) -> float:
    """Blend vector cosine similarity and exact lexical token match cleanly."""
    lexical = lexical_overlap_score(query, chunk_text)
    if not query_vec or not chunk_vec or len(query_vec) != len(chunk_vec):
        return lexical
    semantic = max(0.0, cosine_similarity(query_vec, chunk_vec))
    return (0.72 * semantic) + (0.28 * lexical)


class GeminiProvider(LLMProvider):
    name = "gemini"
    supports_semantic_embeddings = True

    def __init__(self, api_key: str, model: str, embedding_model: str = "gemini-embedding-001") -> None:
        self.api_key = api_key
        self.model = model
        self.embedding_model = embedding_model

    async def generate(self, *, system_prompt: str, messages: list[dict[str, str]], temperature: float = 0.3) -> LLMResult:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.api_key)
        transcript = "\n\n".join(f"{m['role'].upper()}: {m['content']}" for m in messages)
        resp = await client.aio.models.generate_content(
            model=self.model,
            contents=transcript,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=temperature,
            ),
        )
        usage = getattr(resp, "usage_metadata", None)
        return LLMResult(
            text=(getattr(resp, "text", None) or "").strip(),
            model=self.model,
            prompt_tokens=int(getattr(usage, "prompt_token_count", 0) or 0),
            completion_tokens=int(getattr(usage, "candidates_token_count", 0) or 0),
        )

    async def generate_stream(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
    ) -> AsyncIterator[str]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.api_key)
        transcript = "\n\n".join(f"{m['role'].upper()}: {m['content']}" for m in messages)
        stream = await client.aio.models.generate_content_stream(
            model=self.model,
            contents=transcript,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=temperature,
            ),
        )
        async for chunk in stream:
            piece = getattr(chunk, "text", None)
            if piece:
                yield piece

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            from google import genai

            client = genai.Client(api_key=self.api_key)
            vectors: list[list[float]] = []
            for start in range(0, len(texts), 50):
                batch = [t[:8000] if t else " " for t in texts[start : start + 50]]
                resp = await client.aio.models.embed_content(
                    model=self.embedding_model,
                    contents=batch,
                )
                for emb in getattr(resp, "embeddings", None) or []:
                    vals = [float(v) for v in (getattr(emb, "values", None) or [])]
                    if vals:
                        vectors.append(vals)
            if len(vectors) == len(texts):
                return vectors
        except Exception as exc:
            logger.warning("Gemini embedding fallback to local hash", extra={"extra_data": {"error": str(exc)[:180]}})
        return [local_hash_embedding(t) for t in texts]


class GroqProvider(LLMProvider):
    name = "groq"

    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model

    async def generate(self, *, system_prompt: str, messages: list[dict[str, str]], temperature: float = 0.3) -> LLMResult:
        from groq import AsyncGroq

        async with AsyncGroq(api_key=self.api_key, timeout=60.0) as client:
            full_msgs = [{"role": "system", "content": system_prompt}, *messages]
            resp = await client.chat.completions.create(model=self.model, messages=full_msgs, temperature=temperature)
            choices = getattr(resp, "choices", None) or []
            choice = (choices[0].message.content or "") if choices else ""
            usage = getattr(resp, "usage", None)
            return LLMResult(
                text=choice.strip(),
                model=self.model,
                prompt_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
                completion_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
            )

    async def generate_stream(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
    ) -> AsyncIterator[str]:
        from groq import AsyncGroq

        async with AsyncGroq(api_key=self.api_key, timeout=60.0) as client:
            full_msgs = [{"role": "system", "content": system_prompt}, *messages]
            stream = await client.chat.completions.create(
                model=self.model,
                messages=full_msgs,
                temperature=temperature,
                stream=True,
            )
            async for event in stream:
                choices = getattr(event, "choices", None) or []
                if choices:
                    piece = getattr(choices[0].delta, "content", None)
                    if piece:
                        yield piece


class OpenAIProvider(LLMProvider):
    name = "openai"
    supports_semantic_embeddings = True

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        embedding_model: str = "text-embedding-3-small",
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
        self.embedding_model = embedding_model

    async def generate(self, *, system_prompt: str, messages: list[dict[str, str]], temperature: float = 0.3) -> LLMResult:
        from openai import AsyncOpenAI

        async with AsyncOpenAI(api_key=self.api_key, base_url=self.base_url or None, timeout=60.0) as client:
            full_msgs = [{"role": "system", "content": system_prompt}, *messages]
            resp = await client.chat.completions.create(model=self.model, messages=full_msgs, temperature=temperature)
            choices = getattr(resp, "choices", None) or []
            choice = (choices[0].message.content or "") if choices else ""
            usage = getattr(resp, "usage", None)
            return LLMResult(
                text=choice.strip(),
                model=self.model,
                prompt_tokens=int(getattr(usage, "prompt_tokens", 0) or 0),
                completion_tokens=int(getattr(usage, "completion_tokens", 0) or 0),
            )

    async def generate_stream(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
    ) -> AsyncIterator[str]:
        from openai import AsyncOpenAI

        async with AsyncOpenAI(api_key=self.api_key, base_url=self.base_url or None, timeout=60.0) as client:
            full_msgs = [{"role": "system", "content": system_prompt}, *messages]
            stream = await client.chat.completions.create(
                model=self.model,
                messages=full_msgs,
                temperature=temperature,
                stream=True,
            )
            async for event in stream:
                choices = getattr(event, "choices", None) or []
                if choices:
                    piece = getattr(choices[0].delta, "content", None)
                    if piece:
                        yield piece

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            from openai import AsyncOpenAI

            async with AsyncOpenAI(api_key=self.api_key, base_url=self.base_url or None, timeout=60.0) as client:
                vectors: list[list[float]] = []
                for start in range(0, len(texts), 64):
                    batch = [t[:8000] if t else " " for t in texts[start : start + 64]]
                    resp = await client.embeddings.create(model=self.embedding_model, input=batch)
                    ordered = sorted(resp.data, key=lambda d: d.index)
                    vectors.extend([float(v) for v in item.embedding] for item in ordered)
                if len(vectors) == len(texts):
                    return vectors
        except Exception as exc:
            logger.warning("OpenAI embedding fallback to local hash", extra={"extra_data": {"error": str(exc)[:180]}})
        return [local_hash_embedding(t) for t in texts]


def resolve_ai_provider(provider_name: str | None = None, settings: Settings | None = None) -> LLMProvider:
    """Instantiate configured LLM provider without exposing API keys."""
    cfg = settings or get_settings()
    if not cfg.AI_MODULE_ENABLED:
        raise OfficeHubError("AI Assistant module is disabled on this server.", code="AI_DISABLED", status_code=503)

    target = (provider_name or cfg.DEFAULT_AI_PROVIDER or "gemini").lower()
    if target == "gemini" and cfg.GEMINI_API_KEY:
        return GeminiProvider(cfg.GEMINI_API_KEY, cfg.GEMINI_MODEL, cfg.GEMINI_EMBEDDING_MODEL)
    if target == "groq" and cfg.GROQ_API_KEY:
        return GroqProvider(cfg.GROQ_API_KEY, cfg.GROQ_MODEL)
    if target == "openai" and cfg.OPENAI_API_KEY:
        return OpenAIProvider(cfg.OPENAI_API_KEY, cfg.OPENAI_MODEL, cfg.OPENAI_BASE_URL, cfg.OPENAI_EMBEDDING_MODEL)

    if cfg.GEMINI_API_KEY:
        return GeminiProvider(cfg.GEMINI_API_KEY, cfg.GEMINI_MODEL, cfg.GEMINI_EMBEDDING_MODEL)
    if cfg.GROQ_API_KEY:
        return GroqProvider(cfg.GROQ_API_KEY, cfg.GROQ_MODEL)
    if cfg.OPENAI_API_KEY:
        return OpenAIProvider(cfg.OPENAI_API_KEY, cfg.OPENAI_MODEL, cfg.OPENAI_BASE_URL, cfg.OPENAI_EMBEDDING_MODEL)

    raise OfficeHubError(
        "No AI provider API key is configured on the server. Set GEMINI_API_KEY, GROQ_API_KEY, or OPENAI_API_KEY in .env.",
        code="AI_NOT_CONFIGURED",
        status_code=503,
    )


def resolve_embedding_provider(provider_name: str | None = None, settings: Settings | None = None) -> LLMProvider | None:
    """Return a semantic-embedding-capable provider if configured (Gemini or OpenAI)."""
    cfg = settings or get_settings()
    if not cfg.AI_MODULE_ENABLED:
        return None
    target = (provider_name or cfg.DEFAULT_AI_PROVIDER or "gemini").lower()
    if target == "gemini" and cfg.GEMINI_API_KEY:
        return GeminiProvider(cfg.GEMINI_API_KEY, cfg.GEMINI_MODEL, cfg.GEMINI_EMBEDDING_MODEL)
    if target == "openai" and cfg.OPENAI_API_KEY:
        return OpenAIProvider(cfg.OPENAI_API_KEY, cfg.OPENAI_MODEL, cfg.OPENAI_BASE_URL, cfg.OPENAI_EMBEDDING_MODEL)
    if cfg.GEMINI_API_KEY:
        return GeminiProvider(cfg.GEMINI_API_KEY, cfg.GEMINI_MODEL, cfg.GEMINI_EMBEDDING_MODEL)
    if cfg.OPENAI_API_KEY:
        return OpenAIProvider(cfg.OPENAI_API_KEY, cfg.OPENAI_MODEL, cfg.OPENAI_BASE_URL, cfg.OPENAI_EMBEDDING_MODEL)
    return None


_AI_TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".csv", ".tsv", ".log", ".yaml", ".yml", ".html", ".htm"}
_AI_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def extract_document_pages_with_stats(path: Path, *, ocr_fallback: bool = True) -> tuple[list[tuple[int, str]], int]:
    """Extract (page_number, text) pairs with optional OCR fallback for scanned PDFs and images."""
    ext = path.suffix.lower()
    ocr_pages = 0

    if ext == ".pdf":
        try:
            doc = pymupdf.open(str(path), filetype="pdf")
        except Exception as exc:
            raise CorruptedFileError("The PDF file appears corrupted or invalid.") from exc
        try:
            if doc.needs_pass:
                raise ValidationError("Unlock encrypted PDF before sending to AI Assistant.")
            pages: list[tuple[int, str]] = []
            for idx in range(doc.page_count):
                page = doc[idx]
                txt = page.get_text("text").strip()
                if ocr_fallback and len(txt) < 20:
                    try:
                        pix = page.get_pixmap(dpi=150, alpha=False)
                        img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
                        ocr_txt, _boxes, _engine = run_ocr_on_image(img)
                        if len(ocr_txt.strip()) > len(txt):
                            txt = ocr_txt.strip()
                            ocr_pages += 1
                    except Exception as exc:
                        logger.warning("PDF page OCR fallback skipped", extra={"extra_data": {"page": idx + 1, "error": str(exc)[:140]}})
                pages.append((idx + 1, txt))
            return pages, ocr_pages
        finally:
            doc.close()

    if ext in _AI_IMAGE_EXTENSIONS:
        if not ocr_fallback:
            raise ValidationError("OCR fallback is required to index image files.")
        try:
            with Image.open(path) as img:
                ocr_txt, _boxes, _engine = run_ocr_on_image(img.convert("RGB"))
            return ([(1, ocr_txt)] if ocr_txt.strip() else []), (1 if ocr_txt.strip() else 0)
        except Exception as exc:
            raise CorruptedFileError("Unable to extract text from the uploaded image.") from exc

    if ext == ".pptx":
        try:
            prs = Presentation(str(path))
        except Exception as exc:
            raise CorruptedFileError("The PowerPoint file appears corrupted or invalid.") from exc
        slides: list[tuple[int, str]] = []
        for s_idx, slide in enumerate(prs.slides, start=1):
            parts: list[str] = []
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False) and shape.text_frame:
                    t = shape.text_frame.text.strip()
                    if t:
                        parts.append(t)
                elif getattr(shape, "has_table", False) and shape.table:
                    for row in shape.table.rows:
                        row_txt = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                        if row_txt:
                            parts.append(row_txt)
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                note = slide.notes_slide.notes_text_frame.text.strip()
                if note:
                    parts.append(f"Speaker Notes: {note}")
            slides.append((s_idx, "\n".join(parts)))
        return slides, 0

    if ext == ".docx":
        try:
            wdoc = docx.Document(str(path))
        except Exception as exc:
            raise CorruptedFileError("The DOCX document appears corrupted or invalid.") from exc
        lines = [p.text.strip() for p in wdoc.paragraphs if p.text.strip()]
        for table in wdoc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    lines.append(" | ".join(cells))
        docx_pages: list[tuple[int, str]] = []
        step = 15
        for i in range(0, max(1, len(lines)), step):
            docx_pages.append((i // step + 1, "\n".join(lines[i : i + step])))
        return docx_pages, 0

    if ext in {".xlsx", ".xls", ".csv", ".json"}:
        summary = inspect_spreadsheet(path)
        text = (
            f"Sheets: {summary['sheets']}\n"
            f"Rows: {summary['row_count']}, Columns: {summary['columns']}\n"
            f"Statistics: {summary['stats']}\n"
            f"Sample Rows: {summary['preview_rows'][:25]}"
        )
        return [(1, text)], 0

    if ext not in _AI_TEXT_EXTENSIONS:
        raise ValidationError(f"File format '{ext or 'none'}' does not contain extractable text for AI indexing.")

    text = path.read_text(encoding="utf-8", errors="replace")
    return [(1, text)], 0


def extract_document_pages(path: Path, *, ocr_fallback: bool = True) -> list[tuple[int, str]]:
    """Extract (page_number, text) pairs from PDF, scanned images, PPTX, DOCX, TXT, MD, or tabular files."""
    pages, _ocr = extract_document_pages_with_stats(path, ocr_fallback=ocr_fallback)
    return pages


def semantic_chunk_pages(
    pages: list[tuple[int, str]],
    *,
    chunk_size: int = 850,
    overlap: int = 150,
) -> list[dict[str, Any]]:
    """Split extracted pages along paragraph/sentence boundaries while keeping source page numbers."""
    chunks: list[dict[str, Any]] = []
    chunk_idx = 0
    step = max(1, chunk_size - min(overlap, chunk_size - 1))
    for page_num, text in pages:
        clean = re.sub(r"\n{3,}", "\n\n", text).strip()
        if not clean:
            continue
        sentences = re.split(r"(?<=[.!?])\s+|\n\n+", clean)
        current = ""
        for sent in sentences:
            sent = sent.strip()
            if not sent:
                continue
            if len(sent) > chunk_size:
                if current:
                    chunks.append({"page_number": page_num, "chunk_index": chunk_idx, "content": current})
                    chunk_idx += 1
                    current = ""
                for off in range(0, len(sent), step):
                    chunks.append({"page_number": page_num, "chunk_index": chunk_idx, "content": sent[off : off + chunk_size]})
                    chunk_idx += 1
                continue
            if len(current) + len(sent) + 1 <= chunk_size:
                current = f"{current} {sent}".strip()
            else:
                chunks.append({"page_number": page_num, "chunk_index": chunk_idx, "content": current})
                chunk_idx += 1
                tail = current[-overlap:] if overlap and len(current) > overlap else ""
                candidate = f"{tail} {sent}".strip()
                if len(candidate) <= chunk_size:
                    current = candidate
                else:
                    current = sent
        if current:
            chunks.append({"page_number": page_num, "chunk_index": chunk_idx, "content": current})
            chunk_idx += 1
    return chunks


TASK_SYSTEM_PROMPTS: dict[str, str] = {
    "summarize": "You are an executive assistant. Produce a clear, structured summary with key takeaways and action items.",
    "grammar": "You are a precise copy editor. Fix grammar, spelling, and punctuation while preserving original meaning and tone.",
    "rewrite": "Rewrite the provided text clearly in the requested tone without inventing facts.",
    "email_writer": "Draft a polished, professional email tailored to the context, recipient, and tone provided.",
    "meeting_notes": "Organize the raw transcript/notes into Agenda, Key Decisions, Action Items (with owners), and Open Questions.",
    "translate": "Translate the provided content accurately into the target language while preserving formatting.",
    "resume_analyzer": "Evaluate the resume against the role/criteria: list strengths, skill gaps, ATS keyword suggestions, and concrete bullet improvements.",
    "cover_letter": "Write a compelling, customized cover letter connecting the candidate's experience to the target role.",
    "spreadsheet_insights": "Analyze the provided tabular statistics and sample rows to uncover trends, anomalies, and data quality insights.",
    "keywords": "Extract the top 10-15 ranked keywords and key phrases as a clean structured list.",
    "classify": "Classify the document into its primary category, document type, audience, and confidence rationale.",
}
