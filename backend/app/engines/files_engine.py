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

from app.core.exceptions import ValidationError
from app.engines.common import ProgressCb
from app.utils.file_security import sanitize_filename, validate_zip_archive


def create_zip(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    if not inputs:
        raise ValidationError("Upload at least one file to create a ZIP archive.")
    archive_name = sanitize_filename(str(params.get("archive_name", "officehub_bundle.zip")))
    if not archive_name.lower().endswith(".zip"):
        archive_name += ".zip"

    buf = io.BytesIO()
    used_names: set[str] = set()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, p in enumerate(inputs):
            progress(int(15 + (idx / len(inputs)) * 80), f"Compressing {p.name}")
            name = p.name
            while name in used_names:
                name = f"{p.stem}_{idx}{p.suffix}"
            used_names.add(name)
            zf.write(p, arcname=name)

    return {
        "outputs": [{"data": buf.getvalue(), "filename": archive_name, "mime_type": "application/zip"}],
        "metadata": {"file_count": len(inputs)},
        "engine_used": "zipfile",
    }


def extract_zip(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    progress(20, "Validating ZIP archive structure against zip-slip and ZIP bombs")
    infos = validate_zip_archive(inputs[0])
    outputs: list[dict[str, Any]] = []
    entries: list[dict[str, Any]] = []

    with zipfile.ZipFile(inputs[0], "r") as zf:
        non_dirs = [i for i in infos if not i.is_dir()]
        for idx, info in enumerate(non_dirs):
            progress(int(30 + (idx / max(1, len(non_dirs))) * 65), f"Extracting {info.filename}")
            raw = zf.read(info.filename)
            safe_name = sanitize_filename(info.filename)
            guessed, _ = mimetypes.guess_type(safe_name)
            outputs.append(
                {
                    "data": raw,
                    "filename": safe_name,
                    "mime_type": guessed or "application/octet-stream",
                }
            )
            entries.append({"path": info.filename, "size_bytes": len(raw)})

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
        data = p.read_bytes()
        total_bytes += len(data)
        kind = filetype.guess(data[:8192])
        guessed_mime, _ = mimetypes.guess_type(p.name)
        report.append(
            {
                "filename": p.name,
                "extension": p.suffix.lower(),
                "size_bytes": len(data),
                "detected_mime": kind.mime if kind else (guessed_mime or "application/octet-stream"),
                "detected_ext": f".{kind.extension}" if kind else p.suffix.lower(),
                "md5": hashlib.md5(data).hexdigest(),
                "sha1": hashlib.sha1(data).hexdigest(),
                "sha256": hashlib.sha256(data).hexdigest(),
                "sha512": hashlib.sha512(data).hexdigest(),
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
    seq_start = int(params.get("start_number", 1))
    lowercase = bool(params.get("lowercase", False))

    buf = io.BytesIO()
    mappings: list[dict[str, str]] = []
    used: set[str] = set()

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, p in enumerate(inputs):
            progress(int(15 + (idx / max(1, len(inputs))) * 80), f"Renaming {p.name}")
            stem = p.stem
            ext = p.suffix
            if find_str:
                stem = re.sub(find_str, replace_str, stem) if use_regex else stem.replace(find_str, replace_str)
            seq_part = f"_{seq_start + idx:03d}" if add_seq else ""
            new_name = sanitize_filename(f"{prefix}{stem}{suffix}{seq_part}{ext}")
            if lowercase:
                new_name = new_name.lower()
            while new_name in used:
                new_name = f"{Path(new_name).stem}_{idx}{Path(new_name).suffix}"
            used.add(new_name)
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
        data = p.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        by_hash[digest].append({"filename": p.name, "size_bytes": len(data)})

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
