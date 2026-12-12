"""File management tools: ZIP create/extract, magic-byte inspection, checksums, bulk rename, duplicate detection, text merge."""

from __future__ import annotations

import hashlib
import io
import mimetypes
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

import filetype

from app.core.config import get_settings
from app.core.exceptions import EncryptedDocumentError, FileTooLargeError, ValidationError
from app.engines.common import ProgressCb
from app.utils.file_security import sanitize_filename, validate_zip_archive


def _stream_hashes(path: Path) -> tuple[int, str, str, str, str, bytes]:
    md5 = hashlib.md5()
    sha1 = hashlib.sha1()
    sha256 = hashlib.sha256()
    sha512 = hashlib.sha512()
    total = 0
    head = b""
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            if len(head) < 8192:
                head += chunk[: 8192 - len(head)]
            total += len(chunk)
            md5.update(chunk)
            sha1.update(chunk)
            sha256.update(chunk)
            sha512.update(chunk)
    return total, md5.hexdigest(), sha1.hexdigest(), sha256.hexdigest(), sha512.hexdigest(), head


def _unique_name(base_name: str, used: set[str]) -> str:
    candidate = base_name
    counter = 2
    stem = Path(base_name).stem
    suffix = Path(base_name).suffix
    while candidate in used:
        candidate = f"{stem}_{counter}{suffix}"
        counter += 1
    used.add(candidate)
    return candidate


def create_zip(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    if not inputs:
        raise ValidationError("Upload at least one file to create a ZIP archive.")
    archive_name = sanitize_filename(str(params.get("archive_name") or "officehub_bundle.zip"))
    if not archive_name.lower().endswith(".zip"):
        archive_name += ".zip"

    buf = io.BytesIO()
    used_names: set[str] = set()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, p in enumerate(inputs):
            progress(int(15 + (idx / len(inputs)) * 80), f"Compressing {p.name}")
            name = _unique_name(sanitize_filename(p.name), used_names)
            zf.write(p, arcname=name)

    return {
        "outputs": [{"data": buf.getvalue(), "filename": archive_name, "mime_type": "application/zip"}],
        "metadata": {"file_count": len(inputs)},
        "engine_used": "zipfile",
    }


def extract_zip(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    progress(20, "Validating ZIP archive structure against zip-slip and ZIP bombs")
    infos = validate_zip_archive(inputs[0])
    cfg = get_settings()
    size_cap = cfg.MAX_ZIP_EXTRACT_MB * 1024 * 1024
    ratio_cap = cfg.MAX_ZIP_COMPRESSION_RATIO

    outputs: list[dict[str, Any]] = []
    entries: list[dict[str, Any]] = []
    used_names: set[str] = set()
    cumulative_bytes = 0

    try:
        with zipfile.ZipFile(inputs[0], "r") as zf:
            non_dirs = [i for i in infos if not i.is_dir()]
            for idx, info in enumerate(non_dirs):
                progress(int(30 + (idx / max(1, len(non_dirs))) * 65), f"Extracting {info.filename}")
                if info.flag_bits & 0x1:
                    raise EncryptedDocumentError("Password-protected or encrypted ZIP entries cannot be extracted.")
                buf = io.BytesIO()
                entry_actual = 0
                with zf.open(info, "r") as src:
                    while chunk := src.read(65536):
                        entry_actual += len(chunk)
                        cumulative_bytes += len(chunk)
                        if cumulative_bytes > size_cap:
                            raise FileTooLargeError("ZIP extracted contents exceed security size limit.")
                        if info.compress_size > 0 and (entry_actual / info.compress_size) > ratio_cap:
                            raise ValidationError(
                                "Suspicious actual compression ratio detected (ZIP bomb blocked).",
                                code="ZIP_BOMB_DETECTED",
                            )
                        buf.write(chunk)
                raw = buf.getvalue()
                safe_name = _unique_name(sanitize_filename(info.filename), used_names)
                guessed, _ = mimetypes.guess_type(safe_name)
                outputs.append(
                    {
                        "data": raw,
                        "filename": safe_name,
                        "mime_type": guessed or "application/octet-stream",
                    }
                )
                entries.append({"path": info.filename, "size_bytes": len(raw)})
    except zipfile.BadZipFile as exc:
        raise ValidationError("Archive is corrupted or not a valid ZIP file.", code="CORRUPTED_FILE") from exc
    except RuntimeError as exc:
        if "encrypted" in str(exc).lower() or "password" in str(exc).lower():
            raise EncryptedDocumentError("Password-protected ZIP archives cannot be extracted.") from exc
        raise ValidationError(f"Unable to extract ZIP entry: {exc}") from exc
    except NotImplementedError as exc:
        raise ValidationError("ZIP compression method is not supported.") from exc

    if not outputs:
        raise ValidationError("ZIP archive contains no extractable files.")

    return {
        "outputs": outputs,
        "metadata": {"extracted_count": len(outputs), "entries": entries},
        "engine_used": "zipfile-guarded",
    }


def inspect_files(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    report: list[dict[str, Any]] = []
    total_bytes = 0
    for idx, p in enumerate(inputs):
        progress(int(15 + (idx / max(1, len(inputs))) * 80), f"Inspecting {p.name}")
        size, md5, sha1, sha256, sha512, head = _stream_hashes(p)
        total_bytes += size
        kind = filetype.guess(head)
        guessed_mime, _ = mimetypes.guess_type(p.name)
        report.append(
            {
                "filename": p.name,
                "extension": p.suffix.lower(),
                "size_bytes": size,
                "detected_mime": kind.mime if kind else (guessed_mime or "application/octet-stream"),
                "detected_ext": f".{kind.extension}" if kind else p.suffix.lower(),
                "md5": md5,
                "sha1": sha1,
                "sha256": sha256,
                "sha512": sha512,
            }
        )

    return {
        "outputs": [],
        "metadata": {"files": report, "total_bytes": total_bytes, "file_count": len(report)},
        "engine_used": "filetype+hashlib",
    }


def bulk_rename_files(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    prefix = str(params.get("prefix", ""))
    suffix = str(params.get("suffix", ""))
    find_str = str(params.get("find", ""))
    replace_str = str(params.get("replace", ""))
    use_regex = bool(params.get("regex", False))
    add_seq = bool(params.get("sequential", True))
    try:
        seq_start = int(params.get("start_number", 1))
    except (ValueError, TypeError) as exc:
        raise ValidationError("start_number must be an integer.") from exc
    lowercase = bool(params.get("lowercase", False))

    if use_regex and len(find_str) > 200:
        raise ValidationError("Regex pattern exceeds maximum allowed length (200 characters).")
    compiled_pat = None
    if find_str and use_regex:
        try:
            compiled_pat = re.compile(find_str)
        except re.error as exc:
            raise ValidationError(f"Invalid regular expression: {exc}") from exc

    buf = io.BytesIO()
    mappings: list[dict[str, str]] = []
    used: set[str] = set()

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, p in enumerate(inputs):
            progress(int(15 + (idx / max(1, len(inputs))) * 80), f"Renaming {p.name}")
            stem = p.stem
            ext = p.suffix
            if find_str:
                if compiled_pat is not None:
                    try:
                        stem = compiled_pat.sub(replace_str, stem)
                    except (re.error, IndexError) as exc:
                        raise ValidationError(f"Invalid regex replacement template: {exc}") from exc
                else:
                    stem = stem.replace(find_str, replace_str)
            seq_part = f"_{seq_start + idx:03d}" if add_seq else ""
            raw_new = sanitize_filename(f"{prefix}{stem}{suffix}{seq_part}{ext}")
            if lowercase:
                raw_new = raw_new.lower()
            new_name = _unique_name(raw_new, used)
            zf.write(p, arcname=new_name)
            mappings.append({"original": p.name, "renamed": new_name})

    return {
        "outputs": [{"data": buf.getvalue(), "filename": "renamed_files.zip", "mime_type": "application/zip"}],
        "metadata": {"mappings": mappings, "count": len(mappings)},
        "engine_used": "python-rename",
    }


def detect_duplicate_files(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    if len(inputs) < 2:
        raise ValidationError("Upload at least 2 files to detect duplicates.")
    by_hash: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for idx, p in enumerate(inputs):
        progress(int(15 + (idx / len(inputs)) * 80), f"Hashing {p.name}")
        size, _md5, _sha1, digest, _sha512, _head = _stream_hashes(p)
        by_hash[digest].append({"filename": p.name, "size_bytes": size})

    duplicate_groups = [
        {"sha256": h, "count": len(items), "files": items}
        for h, items in by_hash.items()
        if len(items) > 1
    ]
    wasted_bytes = sum(sum(f["size_bytes"] for f in g["files"][1:]) for g in duplicate_groups)
    return {
        "outputs": [],
        "metadata": {
            "duplicate_groups": duplicate_groups,
            "duplicate_group_count": len(duplicate_groups),
            "wasted_bytes": wasted_bytes,
            "unique_files": len(by_hash),
        },
        "engine_used": "sha256",
    }


def merge_text_files(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    if len(inputs) < 2:
        raise ValidationError("Upload at least 2 text files to merge.")
    include_headers = bool(params.get("include_headers", True))
    separator = str(params.get("separator", "\n\n"))

    chunks: list[str] = []
    for idx, p in enumerate(inputs):
        progress(int(15 + (idx / len(inputs)) * 80), f"Merging {p.name}")
        body = p.read_text(encoding="utf-8", errors="replace")
        if include_headers:
            chunks.append(f"===== {p.name} =====\n{body}")
        else:
            chunks.append(body)

    merged = separator.join(chunks)
    return {
        "outputs": [{"data": merged.encode("utf-8"), "filename": "merged_text.txt", "mime_type": "text/plain"}],
        "metadata": {"file_count": len(inputs), "total_characters": len(merged)},
        "engine_used": "python-text",
    }
