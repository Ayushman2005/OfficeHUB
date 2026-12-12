"""Shared processing helpers: page range parsing, safe PDF opening, LibreOffice CLI, and OCR."""

from __future__ import annotations

import io
import os
import re
import subprocess
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pymupdf as fitz
from PIL import Image
from pypdf import PdfReader

from app.core.config import _find_soffice, _find_tesseract
from app.core.exceptions import CorruptedFileError, EncryptedDocumentError, ProcessingTimeoutError, ValidationError

ProgressCb = Callable[[int, str], None]

_rapid_ocr_instance: Any = None
_RAPID_OCR_LOCK = threading.Lock()
_OCR_LANG_RE = re.compile(r"^[A-Za-z0-9_+]{1,32}$")
_EXT_RE = re.compile(r"^[A-Za-z0-9]{1,12}$")


def parse_page_spec(spec: str, total_pages: int) -> list[int]:
    """Parse 1-based page specification like '1-3,5,7' into deduplicated 0-based page indices."""
    if total_pages <= 0:
        raise ValidationError("Document contains zero pages.")
    raw = spec.strip()
    if not raw or raw.lower() == "all":
        return list(range(total_pages))

    selected: list[int] = []
    seen: set[int] = set()
    for token in raw.split(","):
        part = token.strip()
        if not part:
            continue
        if "-" in part:
            bounds = part.split("-", 1)
            try:
                start = int(bounds[0].strip())
                end = int(bounds[1].strip())
            except ValueError as exc:
                raise ValidationError(f"Invalid page range '{part}'.") from exc
            if start < 1 or end > total_pages or start > end:
                raise ValidationError(f"Page range '{part}' is outside valid bounds 1..{total_pages}.")
            for p in range(start - 1, end):
                if p not in seen:
                    seen.add(p)
                    selected.append(p)
        else:
            try:
                num = int(part)
            except ValueError as exc:
                raise ValidationError(f"Invalid page number '{part}'.") from exc
            if num < 1 or num > total_pages:
                raise ValidationError(f"Page {num} is outside valid bounds 1..{total_pages}.")
            if (num - 1) not in seen:
                seen.add(num - 1)
                selected.append(num - 1)

    if not selected:
        raise ValidationError("No valid pages selected.")
    return selected


def open_fitz_doc(path: Path, *, allow_encrypted: bool = False) -> fitz.Document:
    """Open a PDF with PyMuPDF and map encryption/corruption errors consistently."""
    try:
        doc = fitz.open(str(path), filetype="pdf")
    except Exception as exc:
        raise CorruptedFileError("The PDF file appears corrupted or invalid.") from exc

    if doc.needs_pass and not allow_encrypted:
        doc.close()
        raise EncryptedDocumentError("This PDF is password-protected. Unlock it first using Unlock PDF.")
    if doc.page_count == 0:
        doc.close()
        raise CorruptedFileError("The PDF document has zero pages.")
    return doc


def open_pypdf_reader(path: Path, *, password: str | None = None) -> PdfReader:
    """Open a PDF with pypdf and surface encrypted/corrupted states cleanly."""
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            if password is None:
                raise EncryptedDocumentError("This PDF is password-protected. Unlock it first using Unlock PDF.")
            res = reader.decrypt(password)
            if res == 0:
                raise EncryptedDocumentError("Incorrect password provided for encrypted PDF.")
        if len(reader.pages) == 0:
            raise CorruptedFileError("The PDF document has zero pages.")
    except (EncryptedDocumentError, CorruptedFileError):
        raise
    except Exception as exc:
        raise CorruptedFileError("The PDF file appears corrupted or invalid.") from exc
    return reader


def _terminate_process_tree(proc: subprocess.Popen[str]) -> None:
    """Best-effort termination of a subprocess and any child workers."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                check=False,
                timeout=10,
            )
        else:
            import signal

            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
    try:
        proc.communicate(timeout=5)
    except Exception:
        pass


def run_soffice_convert(input_path: Path, target_ext: str = "pdf") -> bytes | None:
    """Run LibreOffice headless conversion if soffice binary is installed; otherwise return None."""
    if not _EXT_RE.fullmatch(target_ext):
        raise ValidationError(f"Unsupported LibreOffice conversion extension: {target_ext}")
    soffice = _find_soffice()
    if not soffice:
        return None
    with tempfile.TemporaryDirectory() as tmpdir:
        profile_dir = Path(tmpdir) / "lo_profile"
        out_dir = Path(tmpdir) / "out"
        profile_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            soffice,
            "--headless",
            "--invisible",
            "--nocrashreport",
            "--nodefault",
            "--nofirststartwizard",
            "--nolockcheck",
            "--norestore",
            f"-env:UserInstallation={profile_dir.as_uri()}",
            "--convert-to",
            target_ext,
            "--outdir",
            str(out_dir),
            str(input_path),
        ]
        popen_kwargs: dict[str, Any] = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "text": True,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            popen_kwargs["start_new_session"] = True
            env = os.environ.copy()
            env["HOME"] = str(profile_dir)
            popen_kwargs["env"] = env

        proc = subprocess.Popen(cmd, **popen_kwargs)
        try:
            proc.communicate(timeout=120)
        except subprocess.TimeoutExpired:
            _terminate_process_tree(proc)
            return None

        if proc.returncode != 0:
            return None
        produced = list(out_dir.glob(f"*.{target_ext}"))
        if not produced:
            return None
        return produced[0].read_bytes()


def _get_rapid_ocr():
    global _rapid_ocr_instance
    if _rapid_ocr_instance is None:
        with _RAPID_OCR_LOCK:
            if _rapid_ocr_instance is None:
                from rapidocr_onnxruntime import RapidOCR

                _rapid_ocr_instance = RapidOCR()
    return _rapid_ocr_instance


def run_ocr_on_image(img: Image.Image, lang: str = "eng") -> tuple[str, list[dict[str, Any]], str]:
    """Extract text and word/line boxes from a PIL Image via Tesseract or RapidOCR fallback."""
    clean_lang = (lang or "eng").strip() or "eng"
    if not _OCR_LANG_RE.fullmatch(clean_lang):
        raise ValidationError("Invalid OCR language parameter.")

    tesseract_exe = _find_tesseract()
    if tesseract_exe:
        import pytesseract

        pytesseract.pytesseract.tesseract_cmd = tesseract_exe
        try:
            data = pytesseract.image_to_data(
                img,
                lang=clean_lang,
                output_type=pytesseract.Output.DICT,
                timeout=60,
            )
        except RuntimeError as exc:
            raise ProcessingTimeoutError("OCR processing timed out.") from exc

        boxes: list[dict[str, Any]] = []
        line_words: dict[tuple[int, int, int], list[str]] = {}
        line_order: list[tuple[int, int, int]] = []
        blocks = data.get("block_num", [])
        pars = data.get("par_num", [])
        lines_nums = data.get("line_num", [])

        for idx, word in enumerate(data.get("text", [])):
            w_clean = word.strip()
            if not w_clean:
                continue
            key = (
                int(blocks[idx]) if idx < len(blocks) else 0,
                int(pars[idx]) if idx < len(pars) else 0,
                int(lines_nums[idx]) if idx < len(lines_nums) else 0,
            )
            if key not in line_words:
                line_words[key] = []
                line_order.append(key)
            line_words[key].append(w_clean)
            boxes.append(
                {
                    "text": w_clean,
                    "x": int(data["left"][idx]),
                    "y": int(data["top"][idx]),
                    "w": int(data["width"][idx]),
                    "h": int(data["height"][idx]),
                }
            )
        text = "\n".join(" ".join(line_words[k]) for k in line_order).strip()
        return text, boxes, "tesseract"

    ocr = _get_rapid_ocr()
    arr = np.array(img.convert("RGB"))
    result, _ = ocr(arr)
    lines: list[str] = []
    boxes = []
    if result:
        for item in result:
            pts, txt, _score = item
            lines.append(str(txt))
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            boxes.append(
                {
                    "text": str(txt),
                    "x": int(min(xs)),
                    "y": int(min(ys)),
                    "w": int(max(xs) - min(xs)),
                    "h": int(max(ys) - min(ys)),
                }
            )
    return "\n".join(lines).strip(), boxes, "rapidocr-onnxruntime"


def pil_to_bytes(img: Image.Image, fmt: str = "PNG", **save_kwargs: Any) -> bytes:
    """Serialize PIL Image to bytes."""
    buf = io.BytesIO()
    img.save(buf, format=fmt, **save_kwargs)
    return buf.getvalue()
