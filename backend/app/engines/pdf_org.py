"""PDF organization, optimization, and security processing engines."""

from __future__ import annotations

import base64
import binascii
import io
import re
from pathlib import Path
from typing import Any

import pikepdf
import pymupdf as fitz
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.lib.colors import Color
from reportlab.pdfgen import canvas

from app.core.exceptions import CorruptedFileError, EncryptedDocumentError, ValidationError
from app.engines.common import ProgressCb, open_fitz_doc, open_pypdf_reader, parse_page_spec


def _out_pdf(data: bytes, filename: str, metadata: dict[str, Any] | None = None, engine: str = "pypdf") -> dict[str, Any]:
    return {
        "outputs": [{"data": data, "filename": filename, "mime_type": "application/pdf"}],
        "metadata": metadata or {},
        "engine_used": engine,
    }


def merge_pdfs(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    if len(inputs) < 2:
        raise ValidationError("Please upload at least two PDF files to merge.")
    writer = PdfWriter()
    total_pages = 0
    for idx, p in enumerate(inputs):
        progress(int(15 + (idx / len(inputs)) * 70), f"Merging file {idx + 1} of {len(inputs)}")
        reader = open_pypdf_reader(p)
        for page in reader.pages:
            writer.add_page(page)
            total_pages += 1
    buf = io.BytesIO()
    writer.write(buf)
    return _out_pdf(buf.getvalue(), "merged.pdf", {"page_count": total_pages, "merged_files": len(inputs)})


def split_pdf(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    reader = open_pypdf_reader(inputs[0])
    total = len(reader.pages)
    mode = str(params.get("mode", "every_page"))
    outputs: list[dict[str, Any]] = []

    if mode == "ranges":
        ranges_str = str(params.get("ranges", "")).strip()
        if not ranges_str:
            raise ValidationError("Provide comma-separated page ranges such as '1-2,3-5'.")
        groups = [g.strip() for g in ranges_str.split(",") if g.strip()]
        for idx, grp in enumerate(groups):
            progress(int(20 + (idx / len(groups)) * 70), f"Splitting range {grp}")
            pages = parse_page_spec(grp, total)
            writer = PdfWriter()
            for p_idx in pages:
                writer.add_page(reader.pages[p_idx])
            buf = io.BytesIO()
            writer.write(buf)
            outputs.append({"data": buf.getvalue(), "filename": f"split_part_{idx + 1}.pdf", "mime_type": "application/pdf"})
    else:
        for idx in range(total):
            progress(int(20 + (idx / total) * 70), f"Splitting page {idx + 1} of {total}")
            writer = PdfWriter()
            writer.add_page(reader.pages[idx])
            buf = io.BytesIO()
            writer.write(buf)
            outputs.append({"data": buf.getvalue(), "filename": f"page_{idx + 1}.pdf", "mime_type": "application/pdf"})

    return {"outputs": outputs, "metadata": {"split_count": len(outputs), "total_pages": total}, "engine_used": "pypdf"}


def extract_pages(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    reader = open_pypdf_reader(inputs[0])
    pages_spec = str(params.get("pages", "1"))
    indices = parse_page_spec(pages_spec, len(reader.pages))
    writer = PdfWriter()
    for idx, p in enumerate(indices):
        progress(int(20 + (idx / len(indices)) * 70), f"Extracting page {p + 1}")
        writer.add_page(reader.pages[p])
    buf = io.BytesIO()
    writer.write(buf)
    return _out_pdf(buf.getvalue(), "extracted_pages.pdf", {"extracted_count": len(indices)})


def delete_pages(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    reader = open_pypdf_reader(inputs[0])
    total = len(reader.pages)
    to_delete = set(parse_page_spec(str(params.get("pages", "")), total))
    remaining = [i for i in range(total) if i not in to_delete]
    if not remaining:
        raise ValidationError("Cannot delete every page in the PDF.")
    writer = PdfWriter()
    for idx, p in enumerate(remaining):
        progress(int(20 + (idx / len(remaining)) * 70), f"Keeping page {p + 1}")
        writer.add_page(reader.pages[p])
    buf = io.BytesIO()
    writer.write(buf)
    return _out_pdf(buf.getvalue(), "pages_deleted.pdf", {"remaining_pages": len(remaining), "deleted_pages": len(to_delete)})


def reorder_pages(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    reader = open_pypdf_reader(inputs[0])
    total = len(reader.pages)
    raw_order = params.get("order")
    try:
        if isinstance(raw_order, str):
            order = [int(x.strip()) for x in raw_order.split(",") if x.strip()]
        elif isinstance(raw_order, list):
            order = [int(x) for x in raw_order]
        else:
            raise ValidationError("Provide page order as comma-separated 1-based page numbers, e.g. '3,1,2'.")
    except ValueError as exc:
        raise ValidationError("Page order must contain only valid integers.") from exc

    if not order or any(p < 1 or p > total for p in order):
        raise ValidationError(f"All page numbers in order must be within 1..{total}.")
    if len(order) > 2000:
        raise ValidationError("Reordered output cannot exceed 2000 pages.")
    writer = PdfWriter()
    for idx, p in enumerate(order):
        progress(int(20 + (idx / len(order)) * 70), f"Placing page {p}")
        writer.add_page(reader.pages[p - 1])
    buf = io.BytesIO()
    writer.write(buf)
    return _out_pdf(buf.getvalue(), "reordered.pdf", {"page_count": len(order)})


def rotate_pages(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    try:
        angle = int(params.get("angle", 90))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Rotation angle must be an integer multiple of 90.") from exc
    if angle % 90 != 0:
        raise ValidationError("Rotation angle must be a multiple of 90 degrees (90, 180, 270).")
    reader = open_pypdf_reader(inputs[0])
    total = len(reader.pages)
    target = set(parse_page_spec(str(params.get("pages", "all")), total))
    writer = PdfWriter()
    for idx, page in enumerate(reader.pages):
        progress(int(20 + (idx / total) * 70), f"Rotating page {idx + 1}")
        if idx in target:
            page.rotate(angle)
        writer.add_page(page)
    buf = io.BytesIO()
    writer.write(buf)
    return _out_pdf(buf.getvalue(), "rotated.pdf", {"rotated_pages": len(target), "angle": angle})


def duplicate_pages(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    reader = open_pypdf_reader(inputs[0])
    total = len(reader.pages)
    target = set(parse_page_spec(str(params.get("pages", "1")), total))
    try:
        copies = max(1, min(10, int(params.get("copies", 1))))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Copies must be a positive integer.") from exc
    if total + len(target) * copies > 2000:
        raise ValidationError("Resulting duplicated document would exceed maximum 2000-page limit.")
    writer = PdfWriter()
    for idx, page in enumerate(reader.pages):
        progress(int(20 + (idx / total) * 70), f"Processing page {idx + 1}")
        writer.add_page(page)
        if idx in target:
            for _ in range(copies):
                writer.add_page(page)
    buf = io.BytesIO()
    writer.write(buf)
    return _out_pdf(buf.getvalue(), "duplicated.pdf", {"page_count": len(writer.pages)})


def crop_pdf(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    try:
        left = float(params.get("left", 20))
        right = float(params.get("right", 20))
        top = float(params.get("top", 20))
        bottom = float(params.get("bottom", 20))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Crop margins must be valid numbers.") from exc
    if min(left, right, top, bottom) < 0:
        raise ValidationError("Crop margins cannot be negative.")
    doc = open_fitz_doc(inputs[0])
    try:
        total = doc.page_count
        sorted_targets = sorted(parse_page_spec(str(params.get("pages", "all")), total))
        for p_i, idx in enumerate(sorted_targets):
            progress(int(20 + (p_i / max(1, len(sorted_targets))) * 70), f"Cropping page {idx + 1}")
            page = doc[idx]
            rect = page.rect
            new_rect = fitz.Rect(
                rect.x0 + left,
                rect.y0 + top,
                rect.x1 - right,
                rect.y1 - bottom,
            )
            if new_rect.width <= 10 or new_rect.height <= 10:
                raise ValidationError("Crop margins are too large for page dimensions.")
            unrotated_rect = (new_rect * page.derotation_matrix) & page.mediabox
            if unrotated_rect.width <= 10 or unrotated_rect.height <= 10:
                raise ValidationError("Crop margins fall outside page bounds.")
            page.set_cropbox(unrotated_rect)
        data = doc.tobytes(garbage=3, deflate=True)
    finally:
        doc.close()
    return _out_pdf(data, "cropped.pdf", {"cropped_pages": len(sorted_targets)}, engine="pymupdf")


def compress_pdf(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    level = str(params.get("level", "medium"))
    presets = {
        "low": {"dpi": 180, "quality": 82, "grayscale": False},
        "medium": {"dpi": 130, "quality": 65, "grayscale": False},
        "high": {"dpi": 96, "quality": 45, "grayscale": False},
        "scanned": {"dpi": 110, "quality": 50, "grayscale": True},
    }
    cfg = presets.get(level, presets["medium"])
    try:
        image_quality = int(params.get("image_quality", cfg["quality"]))
        max_dpi = int(params.get("image_dpi", cfg["dpi"]))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Image quality and DPI must be integers.") from exc
    grayscale = bool(params.get("grayscale_scanned", cfg["grayscale"]))

    orig_bytes = inputs[0].read_bytes()
    doc = open_fitz_doc(inputs[0])
    processed_xrefs: set[int] = set()
    try:
        total = doc.page_count
        for p_idx in range(total):
            progress(int(15 + (p_idx / total) * 65), f"Optimizing page {p_idx + 1} of {total}")
            page = doc[p_idx]
            for img_info in page.get_images(full=True):
                xref = img_info[0]
                smask = img_info[1] if len(img_info) > 1 else 0
                if xref in processed_xrefs or smask:
                    continue
                processed_xrefs.add(xref)
                try:
                    base = doc.extract_image(xref)
                    if not base or not base.get("image"):
                        continue
                    with Image.open(io.BytesIO(base["image"])) as raw_pil:
                        pil_img = raw_pil.convert("L") if grayscale else (raw_pil if raw_pil.mode in ("RGB", "L") else raw_pil.convert("RGB"))
                        scale = min(1.0, max_dpi / 150.0)
                        if scale < 1.0:
                            new_w = max(32, int(pil_img.width * scale))
                            new_h = max(32, int(pil_img.height * scale))
                            pil_img = pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)

                        buf = io.BytesIO()
                        pil_img.save(buf, format="JPEG", quality=max(20, min(95, image_quality)), optimize=True)
                    new_bytes = buf.getvalue()
                    if len(new_bytes) < len(base["image"]):
                        page.replace_image(xref, stream=new_bytes)
                except (OSError, ValueError, RuntimeError):
                    continue

        progress(85, "Compressing PDF object streams")
        fitz_bytes = doc.tobytes(garbage=4, deflate=True, clean=True)
    finally:
        doc.close()

    with pikepdf.open(io.BytesIO(fitz_bytes)) as pdf:
        out_buf = io.BytesIO()
        pdf.save(out_buf, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)
        final_bytes = out_buf.getvalue()

    best_bytes = final_bytes if len(final_bytes) <= len(orig_bytes) else orig_bytes
    return _out_pdf(
        best_bytes,
        "compressed.pdf",
        {
            "level": level,
            "original_size": len(orig_bytes),
            "compressed_size": len(best_bytes),
            "images_optimized": len(processed_xrefs),
        },
        engine="pymupdf+pikepdf",
    )


def repair_pdf(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    progress(35, "Inspecting and rebuilding PDF cross-reference tables")
    try:
        with pikepdf.open(str(inputs[0]), allow_overwriting_input=False) as pdf:
            buf = io.BytesIO()
            pdf.save(buf, fix_metadata_version=True, linearize=True)
            repaired = buf.getvalue()
            pages = len(pdf.pages)
    except pikepdf.PasswordError as exc:
        raise EncryptedDocumentError("Encrypted PDF requires unlocking with a valid password before repair.") from exc
    except Exception as exc:
        raise CorruptedFileError("PDF structure is too severely damaged to recover automatically.") from exc

    return _out_pdf(repaired, "repaired.pdf", {"recovered_pages": pages}, engine="pikepdf")


def protect_pdf(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    user_pw = str(params.get("password", "")).strip()
    owner_pw = str(params.get("owner_password", "")).strip() or user_pw
    if len(user_pw) < 3:
        raise ValidationError("Password must be at least 3 characters.")

    progress(40, "Encrypting PDF with AES-256")
    doc = open_fitz_doc(inputs[0])
    try:
        perm = fitz.PDF_PERM_PRINT | fitz.PDF_PERM_COPY | fitz.PDF_PERM_ANNOTATE
        if not bool(params.get("allow_printing", True)):
            perm &= ~fitz.PDF_PERM_PRINT
        if not bool(params.get("allow_copying", True)):
            perm &= ~fitz.PDF_PERM_COPY
        encrypted = doc.tobytes(
            encryption=fitz.PDF_ENCRYPT_AES_256,
            user_pw=user_pw,
            owner_pw=owner_pw,
            permissions=perm,
        )
    finally:
        doc.close()
    return _out_pdf(encrypted, "protected.pdf", {"encryption": "AES-256"}, engine="pymupdf")


def unlock_pdf(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    password = str(params.get("password", ""))
    if not password:
        raise ValidationError("Provide the valid document password to unlock this PDF.")
    progress(40, "Decrypting PDF with authorized password")
    try:
        with pikepdf.open(str(inputs[0]), password=password) as pdf:
            buf = io.BytesIO()
            pdf.save(buf)
            unlocked = buf.getvalue()
            pages = len(pdf.pages)
    except pikepdf.PasswordError as exc:
        raise EncryptedDocumentError("Incorrect password. Encryption cannot be bypassed.") from exc
    except Exception as exc:
        raise CorruptedFileError("Could not read PDF file.") from exc
    return _out_pdf(unlocked, "unlocked.pdf", {"page_count": pages}, engine="pikepdf")


def watermark_pdf(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    text = str(params.get("text", "CONFIDENTIAL")).strip() or "CONFIDENTIAL"
    try:
        opacity = max(0.05, min(0.9, float(params.get("opacity", 0.25))))
        font_size = max(12, min(120, int(params.get("font_size", 48))))
        angle = int(params.get("angle", 45))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Invalid watermark opacity, font size, or angle.") from exc

    reader = open_pypdf_reader(inputs[0])
    total = len(reader.pages)
    writer = PdfWriter()

    for idx, page in enumerate(reader.pages):
        progress(int(15 + (idx / total) * 75), f"Watermarking page {idx + 1}")
        w = float(page.mediabox.width)
        h = float(page.mediabox.height)
        overlay_buf = io.BytesIO()
        c = canvas.Canvas(overlay_buf, pagesize=(w, h))
        c.saveState()
        c.setFillColor(Color(0.35, 0.35, 0.55, alpha=opacity))
        c.setFont("Helvetica-Bold", font_size)
        c.translate(w / 2.0, h / 2.0)
        c.rotate(angle)
        c.drawCentredString(0, 0, text)
        c.restoreState()
        c.save()

        overlay_page = PdfReader(io.BytesIO(overlay_buf.getvalue())).pages[0]
        added_page = writer.add_page(page)
        added_page.merge_page(overlay_page)

    out = io.BytesIO()
    writer.write(out)
    return _out_pdf(out.getvalue(), "watermarked.pdf", {"page_count": total, "watermark_text": text}, engine="pypdf+reportlab")


def add_page_numbers(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    position = str(params.get("position", "bottom-center"))
    try:
        start_num = int(params.get("start_number", 1))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Start number must be an integer.") from exc
    fmt = str(params.get("format", "Page {n} of {total}"))

    reader = open_pypdf_reader(inputs[0])
    total = len(reader.pages)
    writer = PdfWriter()

    for idx, page in enumerate(reader.pages):
        progress(int(15 + (idx / total) * 75), f"Numbering page {idx + 1}")
        w = float(page.mediabox.width)
        h = float(page.mediabox.height)
        label = fmt.replace("{n}", str(start_num + idx)).replace("{total}", str(total + start_num - 1))

        overlay_buf = io.BytesIO()
        c = canvas.Canvas(overlay_buf, pagesize=(w, h))
        c.setFont("Helvetica", 10)
        c.setFillColor(Color(0.25, 0.25, 0.3, alpha=0.85))
        y = 24 if "bottom" in position else h - 30
        if "left" in position:
            c.drawString(36, y, label)
        elif "right" in position:
            c.drawRightString(w - 36, y, label)
        else:
            c.drawCentredString(w / 2.0, y, label)
        c.save()

        added_page = writer.add_page(page)
        added_page.merge_page(PdfReader(io.BytesIO(overlay_buf.getvalue())).pages[0])

    out = io.BytesIO()
    writer.write(out)
    return _out_pdf(out.getvalue(), "numbered.pdf", {"page_count": total}, engine="pypdf+reportlab")


def redact_pdf(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    raw_terms = params.get("terms", [])
    if isinstance(raw_terms, str):
        terms = [t.strip() for t in re.split(r"[\n,]+", raw_terms) if t.strip()]
    elif isinstance(raw_terms, list):
        terms = [str(t).strip() for t in raw_terms if str(t).strip()]
    else:
        raise ValidationError("Redaction terms must be a list or comma/newline-separated text.")
    rects = params.get("rects", [])
    if not isinstance(rects, list):
        raise ValidationError("Redaction rects must be a list of coordinate objects.")

    if not terms and not rects:
        raise ValidationError("Specify text terms or bounding boxes to permanently redact.")

    doc = open_fitz_doc(inputs[0])
    redaction_count = 0
    try:
        total = doc.page_count
        for idx in range(total):
            progress(int(15 + (idx / total) * 75), f"Redacting page {idx + 1}")
            page = doc[idx]
            for term in terms:
                for hit in page.search_for(term):
                    page.add_redact_annot(hit, fill=(0, 0, 0))
                    redaction_count += 1
            for r in rects:
                if not isinstance(r, dict):
                    raise ValidationError("Each redaction rectangle must be an object.")
                try:
                    r_page = int(r.get("page", 1))
                    rect = fitz.Rect(float(r["x0"]), float(r["y0"]), float(r["x1"]), float(r["y1"])).normalize()
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValidationError("Invalid redaction rectangle coordinates.") from exc
                if r_page == idx + 1 and rect.width > 0 and rect.height > 0:
                    page.add_redact_annot(rect, fill=(0, 0, 0))
                    redaction_count += 1
            page.apply_redactions()
        doc.set_metadata({})
        data = doc.tobytes(garbage=4, deflate=True)
    finally:
        doc.close()

    return _out_pdf(data, "redacted.pdf", {"redactions_applied": redaction_count}, engine="pymupdf")


def sign_pdf(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    try:
        page_num = max(1, int(params.get("page", 1)))
        x = float(params.get("x", 72))
        y = float(params.get("y", 650))
        width = float(params.get("width", 180))
        height = float(params.get("height", 64))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Signature placement coordinates and size must be numeric.") from exc
    if width <= 0 or height <= 0:
        raise ValidationError("Signature width and height must be positive.")
    sig_data_url = str(params.get("signature_data_url", "")).strip()
    typed_sig = str(params.get("typed_signature", "")).strip()

    doc = open_fitz_doc(inputs[0])
    try:
        if page_num > doc.page_count:
            raise ValidationError(f"Page {page_num} exceeds document page count ({doc.page_count}).")
        page = doc[page_num - 1]
        rect = fitz.Rect(x, y, x + width, y + height)

        progress(50, f"Placing electronic signature on page {page_num}")
        if sig_data_url:
            if not re.match(r"^data:image/(png|jpeg|jpg|webp);base64,", sig_data_url, flags=re.IGNORECASE):
                raise ValidationError("Signature image must be a base64 PNG, JPEG, or WebP data URL.")
            b64 = sig_data_url.split(",", 1)[1]
            if len(b64) > 8_000_000:
                raise ValidationError("Signature image exceeds maximum size.")
            try:
                img_bytes = base64.b64decode(b64, validate=True)
                with Image.open(io.BytesIO(img_bytes)) as sig_img:
                    sig_img.verify()
            except (binascii.Error, Exception) as exc:
                raise ValidationError("Invalid signature image payload.") from exc
            page.insert_image(rect, stream=img_bytes, keep_proportion=True)
        elif len(inputs) > 1:
            try:
                with Image.open(inputs[1]) as sig_img:
                    sig_img.verify()
            except Exception as exc:
                raise CorruptedFileError("Uploaded signature file is not a valid image.") from exc
            page.insert_image(rect, filename=str(inputs[1]), keep_proportion=True)
        elif typed_sig:
            page.insert_textbox(rect, typed_sig, fontsize=22, fontname="times-italic", color=(0.08, 0.14, 0.45))
        else:
            raise ValidationError("Draw a signature, upload a signature image, or enter a typed signature.")
        data = doc.tobytes(garbage=3, deflate=True)
    finally:
        doc.close()

    return _out_pdf(data, "signed.pdf", {"signed_page": page_num}, engine="pymupdf")


def edit_pdf_metadata(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    progress(40, "Reading and updating PDF metadata")
    doc = open_fitz_doc(inputs[0])
    try:
        current = dict(doc.metadata or {})
        updated = {
            "title": str(params.get("title") if params.get("title") is not None else (current.get("title") or "")),
            "author": str(params.get("author") if params.get("author") is not None else (current.get("author") or "")),
            "subject": str(params.get("subject") if params.get("subject") is not None else (current.get("subject") or "")),
            "keywords": str(params.get("keywords") if params.get("keywords") is not None else (current.get("keywords") or "")),
            "creator": str(params.get("creator") if params.get("creator") is not None else (current.get("creator") or "OfficeHub")),
        }
        doc.set_metadata(updated)
        data = doc.tobytes(garbage=3, deflate=True)
        result_meta = {"previous": current, "updated": updated, "page_count": doc.page_count}
    finally:
        doc.close()
    return _out_pdf(data, "metadata_updated.pdf", result_meta, engine="pymupdf")
