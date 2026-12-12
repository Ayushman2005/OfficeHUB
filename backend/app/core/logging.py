"""Structured logging with sensitive-field redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

SENSITIVE_KEYS = {
    "password",
    "password_hash",
    "token",
    "access_token",
    "refresh_token",
    "verify_token",
    "reset_token",
    "share_token",
    "id_token",
    "verification_token_preview",
    "reset_token_preview",
    "secret",
    "api_key",
    "accesstoken",
    "emailjs_private_key",
    "smtp_password",
    "authorization",
    "cookie",
    "content",
    "extracted_text",
    "prompt",
    "file_bytes",
}

_BEARER_RE = re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)


def sanitize_log_value(key: str, value: object) -> object:
    """Redact sensitive fields so document contents and secrets never enter logs."""
    if key.lower() in SENSITIVE_KEYS:
        return "[REDACTED]"
    if isinstance(value, str):
        return _BEARER_RE.sub("Bearer [REDACTED]", value)[:500]
    if isinstance(value, dict):
        return {str(k): sanitize_log_value(str(k), v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize_log_value(key, item) for item in value]
    return value


class StructuredJsonFormatter(logging.Formatter):
    """Emit structured single-line JSON log events."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": _BEARER_RE.sub("Bearer [REDACTED]", record.getMessage()),
        }
        extra = getattr(record, "extra_data", None)
        if isinstance(extra, dict):
            for k, v in extra.items():
                payload[k] = sanitize_log_value(k, v)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def _build_file_handler(log_dir: str | Path, formatter: logging.Formatter) -> RotatingFileHandler | None:
    """Create rotating file handler inside log_dir safely."""
    try:
        target_dir = Path(log_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            target_dir / "officehub.log",
            maxBytes=5 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(formatter)
        return handler
    except OSError:
        return None


def configure_logging(
    debug: bool = False,
    log_level: str | None = None,
    log_dir: str | Path = "./logs",
    log_to_file: bool = True,
) -> None:
    """Configure root, file, and Uvicorn access/error loggers cleanly."""
    resolved_name = (log_level or ("DEBUG" if debug else "INFO")).upper()
    level = getattr(logging, resolved_name, logging.DEBUG if debug else logging.INFO)
    formatter = StructuredJsonFormatter()

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)

    file_handler = _build_file_handler(log_dir, formatter) if log_to_file else None

    root = logging.getLogger()
    for existing in list(root.handlers):
        existing.close()
    root.handlers.clear()
    root.addHandler(stream_handler)
    if file_handler is not None:
        root.addHandler(file_handler)
    root.setLevel(level)

    # Keep Uvicorn server and HTTP access logs visible in terminal and written to log file
    access_level = min(level, logging.INFO)
    for uv_name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(uv_name)
        uv_logger.setLevel(access_level)
        if file_handler is not None and not uv_logger.propagate:
            uv_logger.handlers = [
                h for h in uv_logger.handlers if not isinstance(h, RotatingFileHandler)
            ]
            uv_logger.addHandler(file_handler)

    for noisy in ("httpx", "httpcore", "multipart", "aiosqlite", "python_multipart"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Return a module-scoped logger."""
    return logging.getLogger(name)
