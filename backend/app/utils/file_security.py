"""File validation, magic-byte inspection, path traversal guard, ZIP-bomb protection, and ClamAV integration."""

from __future__ import annotations

import hashlib
import mimetypes
import re
import socket
import struct
import zipfile
from pathlib import Path

import filetype
import puremagic

from app.core.config import Settings, get_settings
from app.core.exceptions import FileTooLargeError, UnsupportedFormatError, ValidationError

_FILENAME_CLEAN_RE = re.compile(r'[^A-Za-z0-9._\-\s()]')
_EXECUTABLE_SIGNATURES = (
    b"MZ",          # Windows PE/DLL
    b"\x7fELF",     # Linux ELF
    b"\xca\xfe\xba\xbe",  # Mach-O fat
    b"\xfe\xed\xfa\xce",  # Mach-O 32
    b"\xfe\xed\xfa\xcf",  # Mach-O 64
    b"\xcf\xfa\xed\xfe",  # Mach-O little-endian
)

TEXT_LIKE_EXTENSIONS = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".html", ".htm", ".svg", ".xml", ".log", ".yaml", ".yml"}
OOXML_EXTENSIONS = {".docx", ".xlsx", ".pptx"}

EXTENSION_MIME_MAP = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".csv": "text/csv",
    ".json": "application/json",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".html": "text/html",
    ".htm": "text/html",
    ".svg": "image/svg+xml",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".ico": "image/x-icon",
    ".gif": "image/gif",
    ".zip": "application/zip",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".m4a": "audio/mp4",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".avi": "video/x-msvideo",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
}


def sanitize_filename(filename: str) -> str:
    """Return a safe basename preventing path injection and invalid filesystem characters."""
    raw = filename.replace("\\", "/").split("/")[-1].strip()
    raw = raw.replace("\x00", "")
    if not raw:
        return "untitled.bin"
    cleaned = _FILENAME_CLEAN_RE.sub("_", raw).strip(" .")
    if not cleaned:
        return "untitled.bin"
    if len(cleaned) > 180:
        stem = Path(cleaned).stem[:150]
        suffix = Path(cleaned).suffix[:24]
        cleaned = f"{stem}{suffix}"
    return cleaned


def safe_join(root: Path, *parts: str) -> Path:
    """Resolve child path under root and block any directory traversal attempt."""
    root_resolved = root.resolve()
    target = root_resolved.joinpath(*parts).resolve()
    if not target.is_relative_to(root_resolved):
        raise ValidationError("Path traversal attempt detected.", code="PATH_TRAVERSAL")
    return target


def compute_sha256(data: bytes) -> str:
    """Compute SHA-256 checksum hex string."""
    return hashlib.sha256(data).hexdigest()


def _detect_magic_mime(head: bytes, ext: str) -> str | None:
    """Inspect binary file signature using filetype and puremagic."""
    kind = filetype.guess(head)
    if kind is not None:
        return kind.mime
    try:
        matches = puremagic.magic_string(head)
        if matches:
            return matches[0].mime_type or None
    except Exception:
        pass
    if head.lstrip().startswith(b"%PDF-"):
        return "application/pdf"
    if ext == ".svg" and b"<svg" in head.lower():
        return "image/svg+xml"
    if ext == ".svg":
        return None
    if ext in TEXT_LIKE_EXTENSIONS:
        try:
            head[:4096].decode("utf-8")
            return EXTENSION_MIME_MAP.get(ext, "text/plain")
        except UnicodeDecodeError:
            try:
                head[:4096].decode("latin-1")
                if b"\x00" not in head[:4096]:
                    return EXTENSION_MIME_MAP.get(ext, "text/plain")
            except Exception:
                return None
    return None


def validate_uploaded_bytes(
    data: bytes,
    filename: str,
    *,
    allowed_extensions: set[str] | None = None,
    max_bytes: int | None = None,
) -> tuple[str, str]:
    """Validate uploaded bytes for size, executable spoofing, magic-byte MIME, and allowed types."""
    if not data:
        raise ValidationError("Uploaded file is empty.")

    cfg = get_settings()
    limit = max_bytes if max_bytes is not None else cfg.max_upload_bytes
    if len(data) > limit:
        raise FileTooLargeError(
            f"File exceeds the maximum allowed limit of {round(limit / (1024 * 1024), 2)} MB.",
            details={"max_bytes": limit, "actual_bytes": len(data)},
        )

    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()

    if allowed_extensions is not None and ext not in allowed_extensions:
        raise UnsupportedFormatError(
            f"File extension '{ext or 'none'}' is not supported for this tool.",
            details={"allowed_extensions": sorted(allowed_extensions)},
        )

    head = data[:16384]
    for sig in _EXECUTABLE_SIGNATURES:
        if head.startswith(sig):
            raise UnsupportedFormatError("Executable binaries are strictly rejected.")

    detected_mime = _detect_magic_mime(head, ext)
    if ext == ".pdf" and not head.lstrip().startswith(b"%PDF-"):
        # Allow PDF repair tool to receive slightly damaged PDFs that still contain %PDF header within first 1KB,
        # while rejecting HTML/script polyglot wrappers masquerading as PDFs.
        pdf_offset = data[:1024].find(b"%PDF-")
        prefix = head[:pdf_offset].lower() if pdf_offset > 0 else b""
        if pdf_offset < 0 or b"<html" in prefix or b"<script" in prefix or b"<svg" in prefix:
            raise UnsupportedFormatError("File does not have a valid PDF signature.")
        detected_mime = "application/pdf"

    if ext in OOXML_EXTENSIONS and detected_mime in {"application/zip", "application/x-zip-compressed", None}:
        if head.startswith(b"PK\x03\x04"):
            detected_mime = EXTENSION_MIME_MAP[ext]

    _COMPATIBLE_MIMES: dict[str, set[str]] = {
        ".pdf": {"application/pdf"},
        ".jpg": {"image/jpeg"},
        ".jpeg": {"image/jpeg"},
        ".png": {"image/png"},
        ".webp": {"image/webp"},
        ".gif": {"image/gif"},
        ".bmp": {"image/bmp", "image/x-ms-bmp"},
        ".tif": {"image/tiff"},
        ".tiff": {"image/tiff"},
        ".heic": {"image/heic", "image/heif", "image/avif", "application/octet-stream"},
        ".heif": {"image/heif", "image/heic", "application/octet-stream"},
        ".ico": {"image/x-icon", "image/vnd.microsoft.icon"},
        ".svg": {"image/svg+xml"},
        ".zip": {"application/zip", "application/x-zip-compressed"},
        ".mp3": {"audio/mpeg", "audio/mp3"},
        ".wav": {"audio/wav", "audio/x-wav", "audio/vnd.wave"},
        ".aac": {"audio/aac", "audio/x-aac", "audio/mp4"},
        ".ogg": {"audio/ogg", "application/ogg"},
        ".flac": {"audio/flac", "audio/x-flac"},
        ".m4a": {"audio/mp4", "audio/x-m4a", "video/mp4"},
        ".mp4": {"video/mp4", "application/mp4"},
        ".mov": {"video/quicktime"},
        ".avi": {"video/x-msvideo", "video/avi"},
        ".mkv": {"video/x-matroska"},
        ".webm": {"video/webm", "audio/webm"},
    }
    if ext in _COMPATIBLE_MIMES and detected_mime is not None:
        if detected_mime.lower() not in _COMPATIBLE_MIMES[ext]:
            raise UnsupportedFormatError(
                f"File signature '{detected_mime}' does not match extension '{ext}'."
            )

    if not detected_mime:
        guessed, _ = mimetypes.guess_type(safe_name)
        if ext in TEXT_LIKE_EXTENSIONS and ext != ".svg" and b"\x00" not in head[:4096]:
            detected_mime = guessed or "text/plain"
        else:
            raise UnsupportedFormatError("Could not verify file signature against a supported format.")

    return safe_name, detected_mime


def validate_zip_archive(
    zip_path: Path,
    *,
    max_uncompressed_bytes: int | None = None,
    max_ratio: int | None = None,
    max_entries: int = 2000,
) -> list[zipfile.ZipInfo]:
    """Inspect ZIP central directory before extraction to block zip-slip and ZIP bombs."""
    cfg = get_settings()
    size_cap = max_uncompressed_bytes or (cfg.MAX_ZIP_EXTRACT_MB * 1024 * 1024)
    ratio_cap = max_ratio or cfg.MAX_ZIP_COMPRESSION_RATIO

    try:
        zf = zipfile.ZipFile(zip_path, "r")
    except zipfile.BadZipFile as exc:
        raise ValidationError("Archive is corrupted or not a valid ZIP file.", code="CORRUPTED_FILE") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > max_entries:
            raise ValidationError(f"ZIP archive contains too many entries (max {max_entries}).")

        total_uncompressed = 0
        for info in infos:
            normalized = info.filename.replace("\\", "/")
            if normalized.startswith("/") or ".." in Path(normalized).parts or ":" in normalized:
                raise ValidationError("Unsafe path entry detected inside ZIP archive.", code="PATH_TRAVERSAL")
            # Detect POSIX symlink bit (0120000 << 16)
            unix_mode = (info.external_attr >> 16) & 0o170000
            if unix_mode == 0o120000:
                raise ValidationError("Symlinks inside ZIP archives are rejected.")

            total_uncompressed += info.file_size
            if total_uncompressed > size_cap:
                raise FileTooLargeError("ZIP uncompressed contents exceed security extraction limit.")

            if info.compress_size > 0 and (info.file_size / info.compress_size) > ratio_cap:
                raise ValidationError(
                    "Suspicious compression ratio detected (possible ZIP bomb).",
                    code="ZIP_BOMB_DETECTED",
                )
        return infos


def scan_bytes_with_clamav(data: bytes, settings: Settings | None = None) -> None:
    """Optional ClamAV INSTREAM scan when CLAMAV_ENABLED=true."""
    cfg = settings or get_settings()
    if not cfg.CLAMAV_ENABLED:
        return

    try:
        with socket.create_connection((cfg.CLAMAV_HOST, cfg.CLAMAV_PORT), timeout=10) as sock:
            sock.sendall(b"zINSTREAM\0")
            chunk_size = 65536
            for offset in range(0, len(data), chunk_size):
                chunk = data[offset : offset + chunk_size]
                sock.sendall(struct.pack("!I", len(chunk)) + chunk)
            sock.sendall(struct.pack("!I", 0))
            reply_chunks: list[bytes] = []
            while True:
                part = sock.recv(4096)
                if not part:
                    break
                reply_chunks.append(part)
                if b"\x00" in part or len(b"".join(reply_chunks)) > 16384:
                    break
            reply = b"".join(reply_chunks).decode("utf-8", errors="ignore").strip("\x00 \r\n")
            if "FOUND" in reply or not reply.endswith("OK"):
                raise ValidationError("File rejected by malware scanner.", code="MALWARE_DETECTED")
    except OSError as exc:
        raise ValidationError("Malware scanner unavailable; upload blocked by security policy.") from exc
