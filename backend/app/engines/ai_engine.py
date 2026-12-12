"""Optional multi-provider AI engine with semantic chunking, vector search, page citations, and prompt builders."""

from __future__ import annotations

import hashlib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import docx
import numpy as np
import pymupdf

from app.core.config import Settings, get_settings
from app.core.exceptions import CorruptedFileError, OfficeHubError, ValidationError
from app.engines.spreadsheet_engine import inspect_spreadsheet


@dataclass
class LLMResult:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class LLMProvider(ABC):
    """Abstract base class for pluggable external LLM providers."""

    name: str

    @abstractmethod
    async def generate(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
    ) -> LLMResult:
        raise NotImplementedError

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


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model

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


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str, base_url: str) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url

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


def resolve_ai_provider(provider_name: str | None = None, settings: Settings | None = None) -> LLMProvider:
    """Instantiate configured LLM provider without exposing API keys."""
    cfg = settings or get_settings()
    if not cfg.AI_MODULE_ENABLED:
        raise OfficeHubError("AI Assistant module is disabled on this server.", code="AI_DISABLED", status_code=503)

    target = (provider_name or cfg.DEFAULT_AI_PROVIDER or "gemini").lower()
    if target == "gemini" and cfg.GEMINI_API_KEY:
        return GeminiProvider(cfg.GEMINI_API_KEY, cfg.GEMINI_MODEL)
    if target == "groq" and cfg.GROQ_API_KEY:
        return GroqProvider(cfg.GROQ_API_KEY, cfg.GROQ_MODEL)
    if target == "openai" and cfg.OPENAI_API_KEY:
        return OpenAIProvider(cfg.OPENAI_API_KEY, cfg.OPENAI_MODEL, cfg.OPENAI_BASE_URL)

    if cfg.GEMINI_API_KEY:
        return GeminiProvider(cfg.GEMINI_API_KEY, cfg.GEMINI_MODEL)
    if cfg.GROQ_API_KEY:
        return GroqProvider(cfg.GROQ_API_KEY, cfg.GROQ_MODEL)
    if cfg.OPENAI_API_KEY:
        return OpenAIProvider(cfg.OPENAI_API_KEY, cfg.OPENAI_MODEL, cfg.OPENAI_BASE_URL)

    raise OfficeHubError(
        "No AI provider API key is configured on the server. Set GEMINI_API_KEY, GROQ_API_KEY, or OPENAI_API_KEY in .env.",
        code="AI_NOT_CONFIGURED",
        status_code=503,
    )


_AI_TEXT_EXTENSIONS = {".txt", ".md", ".markdown", ".csv", ".tsv", ".log", ".yaml", ".yml", ".html", ".htm"}


def extract_document_pages(path: Path) -> list[tuple[int, str]]:
    """Extract (page_number, text) pairs from PDF, DOCX, TXT, MD, or tabular files."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        try:
            doc = pymupdf.open(str(path), filetype="pdf")
        except Exception as exc:
            raise CorruptedFileError("The PDF file appears corrupted or invalid.") from exc
        try:
            if doc.needs_pass:
                raise ValidationError("Unlock encrypted PDF before sending to AI Assistant.")
            return [(idx + 1, doc[idx].get_text("text").strip()) for idx in range(doc.page_count)]
        finally:
            doc.close()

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
        pages: list[tuple[int, str]] = []
        step = 15
        for i in range(0, max(1, len(lines)), step):
            pages.append((i // step + 1, "\n".join(lines[i : i + step])))
        return pages

    if ext in {".xlsx", ".xls", ".csv", ".json"}:
        summary = inspect_spreadsheet(path)
        text = (
            f"Sheets: {summary['sheets']}\n"
            f"Rows: {summary['row_count']}, Columns: {summary['columns']}\n"
            f"Statistics: {summary['stats']}\n"
            f"Sample Rows: {summary['preview_rows'][:25]}"
        )
        return [(1, text)]

    if ext not in _AI_TEXT_EXTENSIONS:
        raise ValidationError(f"File format '{ext or 'none'}' does not contain extractable text for AI indexing.")

    text = path.read_text(encoding="utf-8", errors="replace")
    return [(1, text)]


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
