"""PDF conversion and advanced PDF processing engines."""

from __future__ import annotations

import difflib
import io
import re
import tempfile
from pathlib import Path
from typing import Any

import docx
import nh3
import openpyxl
import pdfplumber
import pymupdf as fitz
from PIL import Image, ImageChops, ImageOps
from pptx import Presentation
from pptx.util import Inches, Pt
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xhtml2pdf import pisa

from app.core.exceptions import CorruptedFileError, ValidationError
from app.engines.common import (
    ProgressCb,
    open_fitz_doc,
    pil_to_bytes,
    run_ocr_on_image,
    run_soffice_convert,
)
from app.utils.file_security import validate_zip_archive

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _clean_xml(text: str) -> str:
    return _XML_CTRL_RE.sub("", text)


def _esc_pdf_text(text: str) -> str:
    return _clean_xml(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _deny_external_link(uri: str, _rel: str) -> str:
    if uri.lower().startswith("data:image/"):
        return uri
    return ""


def pdf_to_word(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    from pdf2docx import Converter

    open_fitz_doc(inputs[0]).close()
    progress(25, "Converting PDF layout and tables to DOCX")
    with tempfile.TemporaryDirectory() as tmpdir:
        out_path = Path(tmpdir) / "converted.docx"
        try:
            cv = Converter(str(inputs[0]))
            try:
                cv.convert(str(out_path))
            finally:
                cv.close()
        except Exception as exc:
            raise CorruptedFileError("Failed converting PDF to Word document.") from exc
        data = out_path.read_bytes()
    return {
        "outputs": [
            {
                "data": data,
                "filename": f"{inputs[0].stem}.docx",
                "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            }
        ],
        "metadata": {},
        "engine_used": "pdf2docx",
    }


def word_to_pdf(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    progress(25, "Converting Word document to PDF")
    lo_bytes = run_soffice_convert(inputs[0], "pdf")
    if lo_bytes:
        return {
            "outputs": [{"data": lo_bytes, "filename": f"{inputs[0].stem}.pdf", "mime_type": "application/pdf"}],
            "metadata": {"high_fidelity": True},
            "engine_used": "libreoffice-headless",
        }

    try:
        doc = docx.Document(str(inputs[0]))
    except Exception as exc:
        raise CorruptedFileError("Unable to open Word document for PDF conversion.") from exc
    buf = io.BytesIO()
    pdf_doc = SimpleDocTemplate(buf, pagesize=letter, topMargin=54, bottomMargin=54, leftMargin=54, rightMargin=54)
    styles = getSampleStyleSheet()
    story: list[Any] = []

    for para in doc.paragraphs:
        txt = _clean_xml(para.text.strip())
        if not txt:
            story.append(Spacer(1, 8))
            continue
        style_name = para.style.name.lower() if para.style else ""
        style = styles["Heading1"] if "heading 1" in style_name else (
            styles["Heading2"] if "heading 2" in style_name else styles["BodyText"]
        )
        safe_txt = _esc_pdf_text(txt)
        story.append(Paragraph(safe_txt, style))
        story.append(Spacer(1, 6))

    for tbl in doc.tables:
        rows = [[Paragraph(_esc_pdf_text(cell.text.strip()), styles["BodyText"]) for cell in row.cells] for row in tbl.rows]
        if rows:
            t = Table(rows, repeatRows=1)
            t.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2ff")),
                        ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ]
                )
            )
            story.append(Spacer(1, 8))
            story.append(t)
            story.append(Spacer(1, 10))

    if not story:
        story.append(Paragraph("(Empty Word document)", styles["BodyText"]))

    pdf_doc.build(story)
    return {
        "outputs": [{"data": buf.getvalue(), "filename": f"{inputs[0].stem}.pdf", "mime_type": "application/pdf"}],
        "metadata": {"high_fidelity": False, "fallback_note": "Rendered via Python DOCX-to-ReportLab engine."},
        "engine_used": "python-docx+reportlab",
    }


def pdf_to_ppt(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    doc = open_fitz_doc(inputs[0])
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    try:
        total = doc.page_count
        for idx in range(total):
            progress(int(15 + (idx / total) * 75), f"Converting page {idx + 1} to slide")
            page = doc[idx]
            slide = prs.slides.add_slide(blank_layout)
            pix = page.get_pixmap(dpi=130)
            img_stream = io.BytesIO(pix.tobytes("png"))
            slide.shapes.add_picture(img_stream, Inches(0.25), Inches(0.25), width=Inches(6.2))

            text_box = slide.shapes.add_textbox(Inches(6.7), Inches(0.4), Inches(6.3), Inches(6.7))
            tf = text_box.text_frame
            tf.word_wrap = True
            text = page.get_text("text").strip() or "(No selectable text on page)"
            p = tf.paragraphs[0]
            p.text = text[:3500]
            p.font.size = Pt(11)
    finally:
        doc.close()

    out = io.BytesIO()
    prs.save(out)
    return {
        "outputs": [
            {
                "data": out.getvalue(),
                "filename": f"{inputs[0].stem}.pptx",
                "mime_type": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            }
        ],
        "metadata": {"experimental": True, "slide_count": len(prs.slides)},
        "engine_used": "pymupdf+python-pptx",
    }


def ppt_to_pdf(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    progress(25, "Converting PowerPoint slides to PDF")
    lo_bytes = run_soffice_convert(inputs[0], "pdf")
    if lo_bytes:
        return {
            "outputs": [{"data": lo_bytes, "filename": f"{inputs[0].stem}.pdf", "mime_type": "application/pdf"}],
            "metadata": {"high_fidelity": True},
            "engine_used": "libreoffice-headless",
        }

    try:
        prs = Presentation(str(inputs[0]))
    except Exception as exc:
        raise CorruptedFileError("Unable to open PowerPoint file for PDF conversion.") from exc
    buf = io.BytesIO()
    pdf_doc = SimpleDocTemplate(buf, pagesize=letter, topMargin=42, bottomMargin=42)
    styles = getSampleStyleSheet()
    story: list[Any] = []

    for idx, slide in enumerate(prs.slides, start=1):
        progress(int(25 + (idx / max(1, len(prs.slides))) * 65), f"Rendering slide {idx}")
        story.append(Paragraph(f"Slide {idx}", styles["Heading2"]))
        for shape in slide.shapes:
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    txt = _clean_xml(para.text.strip())
                    if txt:
                        safe_txt = _esc_pdf_text(txt)
                        story.append(Paragraph(safe_txt, styles["BodyText"]))
                        story.append(Spacer(1, 4))
        story.append(Spacer(1, 16))

    if not story:
        story.append(Paragraph("(Empty presentation)", styles["BodyText"]))
    pdf_doc.build(story)
    return {
        "outputs": [{"data": buf.getvalue(), "filename": f"{inputs[0].stem}.pdf", "mime_type": "application/pdf"}],
        "metadata": {"high_fidelity": False, "slide_count": len(prs.slides)},
        "engine_used": "python-pptx+reportlab",
    }


def excel_to_pdf(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    progress(25, "Converting spreadsheet to PDF")
    lo_bytes = run_soffice_convert(inputs[0], "pdf")
    if lo_bytes:
        return {
            "outputs": [{"data": lo_bytes, "filename": f"{inputs[0].stem}.pdf", "mime_type": "application/pdf"}],
            "metadata": {"high_fidelity": True},
            "engine_used": "libreoffice-headless",
        }

    import pandas as pd

    ext = inputs[0].suffix.lower()
    sheets: dict[str, pd.DataFrame] = {}
    try:
        if ext == ".csv":
            sheets["Sheet1"] = pd.read_csv(inputs[0])
        else:
            if ext == ".xlsx":
                validate_zip_archive(inputs[0])
            sheets = pd.read_excel(inputs[0], sheet_name=None)
    except ValidationError:
        raise
    except Exception as exc:
        raise CorruptedFileError(f"Could not read spreadsheet '{inputs[0].name}'.") from exc

    buf = io.BytesIO()
    pdf_doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=28, rightMargin=28, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    story: list[Any] = []

    for sheet_name, df in sheets.items():
        story.append(Paragraph(f"Sheet: {_esc_pdf_text(str(sheet_name))}", styles["Heading2"]))
        story.append(Spacer(1, 6))
        limited = df.head(200).iloc[:, :10].fillna("")
        data = [[_clean_xml(str(c)) for c in limited.columns]] + [[_clean_xml(str(v))[:40] for v in row] for row in limited.to_numpy()]
        tbl = Table(data, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e0e7ff")),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ]
            )
        )
        story.append(tbl)
        story.append(Spacer(1, 14))

    pdf_doc.build(story)
    return {
        "outputs": [{"data": buf.getvalue(), "filename": f"{inputs[0].stem}.pdf", "mime_type": "application/pdf"}],
        "metadata": {"high_fidelity": False, "sheets": list(sheets.keys())},
        "engine_used": "pandas+reportlab",
    }


def pdf_tables_to_excel(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    open_fitz_doc(inputs[0]).close()
    wb = openpyxl.Workbook()
    default_ws = wb.active
    tables_found = 0

    with pdfplumber.open(str(inputs[0])) as pdf:
        total = len(pdf.pages)
        for idx, page in enumerate(pdf.pages, start=1):
            progress(int(15 + (idx / max(1, total)) * 75), f"Scanning page {idx} for tables")
            tables = page.extract_tables() or []
            for t_idx, table in enumerate(tables, start=1):
                tables_found += 1
                ws = default_ws if tables_found == 1 else wb.create_sheet(title=f"P{idx}_T{t_idx}"[:31])
                if tables_found == 1:
                    ws.title = f"P{idx}_T{t_idx}"[:31]
                for row in table:
                    cleaned_row: list[str] = []
                    for cell in row:
                        val = _clean_xml(cell) if cell is not None else ""
                        if val.startswith(_FORMULA_PREFIXES):
                            val = f"'{val}"
                        cleaned_row.append(val)
                    ws.append(cleaned_row)

    if tables_found == 0:
        raise ValidationError("No structured tables were detected in this PDF.")

    out = io.BytesIO()
    wb.save(out)
    return {
        "outputs": [
            {
                "data": out.getvalue(),
                "filename": f"{inputs[0].stem}_tables.xlsx",
                "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            }
        ],
        "metadata": {"tables_extracted": tables_found},
        "engine_used": "pdfplumber+openpyxl",
    }


def images_to_pdf(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    if not inputs:
        raise ValidationError("Upload at least one image file.")
    pil_pages: list[Image.Image] = []
    try:
        for idx, p in enumerate(inputs):
            progress(int(15 + (idx / len(inputs)) * 70), f"Loading image {idx + 1}")
            try:
                with Image.open(p) as raw:
                    raw.load()
                    transposed = ImageOps.exif_transpose(raw)
                    img = transposed.copy() if transposed is raw else transposed
            except Exception as exc:
                raise CorruptedFileError(f"Could not decode image '{p.name}'.") from exc
            if img.mode in ("RGBA", "LA", "P", "PA"):
                bg = Image.new("RGB", img.size, (255, 255, 255))
                if img.mode in ("P", "PA"):
                    img = img.convert("RGBA")
                bg.paste(img, mask=img.split()[-1] if "A" in img.mode else None)
                img = bg
            elif img.mode != "RGB":
                img = img.convert("RGB")
            pil_pages.append(img)

        out = io.BytesIO()
        pil_pages[0].save(out, format="PDF", save_all=True, append_images=pil_pages[1:], resolution=150.0)
        page_count = len(pil_pages)
    finally:
        for im in pil_pages:
            im.close()
    return {
        "outputs": [{"data": out.getvalue(), "filename": "images_combined.pdf", "mime_type": "application/pdf"}],
        "metadata": {"page_count": page_count},
        "engine_used": "pillow",
    }


def pdf_to_images(inputs: list[Path], params: dict[str, Any], progress: ProgressCb, fmt: str = "jpg") -> dict[str, Any]:
    try:
        dpi = max(72, min(300, int(params.get("dpi", 150))))
    except (TypeError, ValueError) as exc:
        raise ValidationError("DPI must be an integer.") from exc
    doc = open_fitz_doc(inputs[0])
    outputs: list[dict[str, Any]] = []
    mime = "image/png" if fmt == "png" else "image/jpeg"
    pil_fmt = "PNG" if fmt == "png" else "JPEG"

    try:
        total = doc.page_count
        for idx in range(total):
            progress(int(15 + (idx / total) * 80), f"Rendering page {idx + 1} of {total}")
            pix = doc[idx].get_pixmap(dpi=dpi)
            img = Image.frombytes("RGB" if pix.n < 4 else "RGBA", (pix.width, pix.height), pix.samples)
            if pil_fmt == "JPEG" and img.mode != "RGB":
                img = img.convert("RGB")
            outputs.append(
                {
                    "data": pil_to_bytes(img, pil_fmt, quality=90) if pil_fmt == "JPEG" else pil_to_bytes(img, "PNG"),
                    "filename": f"page_{idx + 1}.{fmt}",
                    "mime_type": mime,
                }
            )
    finally:
        doc.close()

    return {"outputs": outputs, "metadata": {"rendered_pages": len(outputs), "dpi": dpi}, "engine_used": "pymupdf"}


def html_to_pdf(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    raw_html = str(params.get("html_content", "")).strip()
    if not raw_html and inputs:
        raw_html = inputs[0].read_text(encoding="utf-8", errors="replace")
    if not raw_html:
        raise ValidationError("Upload an HTML file or provide HTML content.")

    progress(35, "Sanitizing HTML and rendering PDF")
    cleaned = nh3.clean(_clean_xml(raw_html), url_schemes={"http", "https", "mailto"})
    wrapped = f"<html><body>{cleaned}</body></html>" if "<html" not in cleaned.lower() else cleaned
    out = io.BytesIO()
    status = pisa.CreatePDF(wrapped, dest=out, link_callback=_deny_external_link)
    if status.err:
        raise ValidationError("Failed to render HTML to PDF.")
    return {
        "outputs": [{"data": out.getvalue(), "filename": "html_converted.pdf", "mime_type": "application/pdf"}],
        "metadata": {},
        "engine_used": "xhtml2pdf+nh3",
    }


def text_to_pdf(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    text = str(params.get("text_content", ""))
    if not text and inputs:
        text = inputs[0].read_text(encoding="utf-8", errors="replace")
    text = _clean_xml(text)
    if not text.strip():
        raise ValidationError("Provide text or upload a non-empty .txt file.")

    progress(45, "Paginating plain text into PDF")
    buf = io.BytesIO()
    pdf_doc = SimpleDocTemplate(buf, pagesize=letter, topMargin=48, bottomMargin=48)
    styles = getSampleStyleSheet()
    story: list[Any] = []
    for line in text.splitlines():
        if not line.strip():
            story.append(Spacer(1, 8))
            continue
        safe = _esc_pdf_text(line)
        story.append(Paragraph(safe, styles["BodyText"]))
    pdf_doc.build(story)
    return {
        "outputs": [{"data": buf.getvalue(), "filename": "text_document.pdf", "mime_type": "application/pdf"}],
        "metadata": {"characters": len(text), "lines": len(text.splitlines())},
        "engine_used": "reportlab",
    }


def pdf_to_text(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    doc = open_fitz_doc(inputs[0])
    chunks: list[str] = []
    try:
        total = doc.page_count
        for idx in range(total):
            progress(int(15 + (idx / total) * 80), f"Extracting text from page {idx + 1}")
            chunks.append(f"--- Page {idx + 1} ---\n{doc[idx].get_text('text').strip()}")
    finally:
        doc.close()

    full_text = "\n\n".join(chunks)
    return {
        "outputs": [{"data": full_text.encode("utf-8"), "filename": f"{inputs[0].stem}.txt", "mime_type": "text/plain"}],
        "metadata": {"pages": len(chunks), "characters": len(full_text), "preview": full_text[:2000]},
        "engine_used": "pymupdf",
    }


def annotate_pdf(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    annotations = params.get("annotations", [])
    highlight_terms = params.get("highlight_terms", [])
    underline_terms = params.get("underline_terms", [])
    if isinstance(highlight_terms, str):
        highlight_terms = [t.strip() for t in highlight_terms.split(",") if t.strip()]
    if isinstance(underline_terms, str):
        underline_terms = [t.strip() for t in underline_terms.split(",") if t.strip()]

    doc = open_fitz_doc(inputs[0])
    applied = 0
    try:
        total = doc.page_count
        for idx in range(total):
            progress(int(15 + (idx / total) * 75), f"Annotating page {idx + 1}")
            page = doc[idx]
            for term in highlight_terms:
                for rect in page.search_for(term):
                    page.add_highlight_annot(rect)
                    applied += 1
            for term in underline_terms:
                for rect in page.search_for(term):
                    page.add_underline_annot(rect)
                    applied += 1
            for item in annotations:
                if not isinstance(item, dict):
                    raise ValidationError("Annotation item must be an object.")
                try:
                    item_page = int(item.get("page", 1))
                except (TypeError, ValueError) as exc:
                    raise ValidationError("Annotation page must be a valid integer.") from exc
                if item_page != idx + 1:
                    continue
                kind = str(item.get("type", "text"))
                try:
                    if kind == "text":
                        pt = fitz.Point(float(item.get("x", 72)), float(item.get("y", 72)))
                        page.insert_text(
                            pt,
                            _clean_xml(str(item.get("text", "Note"))),
                            fontsize=max(6.0, min(96.0, float(item.get("size", 13)))),
                            color=(0.2, 0.25, 0.8),
                        )
                        applied += 1
                    elif kind in {"rect", "circle", "highlight"}:
                        r = fitz.Rect(float(item["x0"]), float(item["y0"]), float(item["x1"]), float(item["y1"])).normalize()
                        if r.width <= 0 or r.height <= 0:
                            continue
                        if kind == "rect":
                            page.draw_rect(r, color=(0.2, 0.35, 0.9), width=1.8)
                        elif kind == "circle":
                            page.draw_oval(r, color=(0.85, 0.2, 0.35), width=1.8)
                        else:
                            page.add_highlight_annot(r)
                        applied += 1
                    else:
                        raise ValidationError(f"Unsupported annotation type: {kind}")
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValidationError("Invalid annotation geometry or fields.") from exc
        data = doc.tobytes(garbage=3, deflate=True)
    finally:
        doc.close()

    return {
        "outputs": [{"data": data, "filename": f"{inputs[0].stem}_annotated.pdf", "mime_type": "application/pdf"}],
        "metadata": {"annotations_applied": applied},
        "engine_used": "pymupdf",
    }


def ocr_pdf(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    lang = str(params.get("lang", "eng"))
    doc = open_fitz_doc(inputs[0])
    out_doc = fitz.open()
    extracted_pages: list[str] = []
    engine_name = "rapidocr-onnxruntime"

    try:
        total = doc.page_count
        for idx in range(total):
            progress(int(10 + (idx / total) * 85), f"Running OCR on page {idx + 1} of {total}")
            page = doc[idx]
            pix = page.get_pixmap(dpi=200, colorspace=fitz.csRGB, alpha=False)
            pil_img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            text, boxes, engine_name = run_ocr_on_image(pil_img, lang=lang)
            extracted_pages.append(f"--- Page {idx + 1} ---\n{text}")

            new_page = out_doc.new_page(width=page.rect.width, height=page.rect.height)
            new_page.insert_image(new_page.rect, stream=pix.tobytes("png"))
            scale_x = page.rect.width / max(1, pix.width)
            scale_y = page.rect.height / max(1, pix.height)
            for box in boxes:
                pt = fitz.Point(box["x"] * scale_x, (box["y"] + box["h"]) * scale_y)
                new_page.insert_text(
                    pt,
                    _clean_xml(str(box["text"])),
                    fontsize=max(6, box["h"] * scale_y * 0.75),
                    render_mode=3,
                )

        searchable_pdf = out_doc.tobytes(garbage=3, deflate=True)
    finally:
        out_doc.close()
        doc.close()

    combined_txt = "\n\n".join(extracted_pages)
    return {
        "outputs": [
            {"data": searchable_pdf, "filename": f"{inputs[0].stem}_searchable.pdf", "mime_type": "application/pdf"},
            {"data": combined_txt.encode("utf-8"), "filename": f"{inputs[0].stem}_ocr.txt", "mime_type": "text/plain"},
        ],
        "metadata": {"pages": len(extracted_pages), "preview": combined_txt[:1500]},
        "engine_used": engine_name,
    }


def search_pdf(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    query = str(params.get("query", "")).strip()
    use_regex = bool(params.get("regex", False))
    if not query:
        raise ValidationError("Provide a search term or regular expression.")
    if len(query) > 200:
        raise ValidationError("Search query cannot exceed 200 characters.")

    pattern = None
    if use_regex:
        try:
            pattern = re.compile(query, re.IGNORECASE)
        except re.error as exc:
            raise ValidationError(f"Invalid regular expression: {exc}") from exc

    doc = open_fitz_doc(inputs[0])
    matches: list[dict[str, Any]] = []
    try:
        total = doc.page_count
        for idx in range(total):
            progress(int(15 + (idx / total) * 80), f"Searching page {idx + 1}")
            page = doc[idx]
            txt = page.get_text("text")
            if pattern:
                found = list(pattern.finditer(txt))
                if found:
                    snippets = [txt[max(0, m.start() - 40) : min(len(txt), m.end() + 40)].strip() for m in found[:5]]
                    highlighted: set[str] = set()
                    for m in found[:50]:
                        frag = m.group(0).strip()
                        if frag and frag not in highlighted:
                            highlighted.add(frag)
                            for h in page.search_for(frag):
                                page.add_highlight_annot(h)
                    matches.append({"page": idx + 1, "count": len(found), "snippets": snippets})
            else:
                hits = page.search_for(query)
                if hits:
                    for h in hits:
                        page.add_highlight_annot(h)
                    matches.append({"page": idx + 1, "count": len(hits), "snippets": [query]})
        highlighted_bytes = doc.tobytes(garbage=3, deflate=True)
    finally:
        doc.close()

    return {
        "outputs": [
            {"data": highlighted_bytes, "filename": f"{inputs[0].stem}_search_highlighted.pdf", "mime_type": "application/pdf"}
        ],
        "metadata": {"query": query, "total_matching_pages": len(matches), "matches": matches},
        "engine_used": "pymupdf",
    }


def compare_pdfs(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    if len(inputs) < 2:
        raise ValidationError("Upload two PDF files to compare.")
    doc_a = open_fitz_doc(inputs[0])
    doc_b: fitz.Document | None = None
    outputs: list[dict[str, Any]] = []

    try:
        doc_b = open_fitz_doc(inputs[1])
        text_a = "\n".join(doc_a[i].get_text("text") for i in range(doc_a.page_count)).splitlines()
        text_b = "\n".join(doc_b[i].get_text("text") for i in range(doc_b.page_count)).splitlines()
        diff_lines = list(difflib.unified_diff(text_a, text_b, fromfile=inputs[0].name, tofile=inputs[1].name, lineterm=""))
        diff_report = "\n".join(diff_lines) or "No textual differences detected."

        max_pages = min(max(doc_a.page_count, doc_b.page_count), 10)
        changed_pages: list[int] = []
        for idx in range(max_pages):
            progress(int(20 + (idx / max(1, max_pages)) * 75), f"Comparing page {idx + 1}")
            if idx < doc_a.page_count and idx < doc_b.page_count:
                pa = doc_a[idx].get_pixmap(dpi=110)
                pb = doc_b[idx].get_pixmap(dpi=110)
                ia = Image.frombytes("RGB", (pa.width, pa.height), pa.samples)
                ib = Image.frombytes("RGB", (pb.width, pb.height), pb.samples).resize(ia.size)
                delta = ImageChops.difference(ia, ib)
                if delta.getbbox() is not None:
                    changed_pages.append(idx + 1)
                    # Blend red tint over differing areas on page B
                    mask = delta.convert("L").point(lambda p: 180 if p > 18 else 0)
                    red_overlay = Image.new("RGB", ia.size, (239, 68, 68))
                    highlighted = ib.copy()
                    highlighted.paste(red_overlay, mask=mask)
                    outputs.append(
                        {
                            "data": pil_to_bytes(highlighted, "PNG"),
                            "filename": f"diff_page_{idx + 1}.png",
                            "mime_type": "image/png",
                        }
                    )
            else:
                changed_pages.append(idx + 1)

        outputs.insert(
            0,
            {"data": diff_report.encode("utf-8"), "filename": "pdf_text_diff.txt", "mime_type": "text/plain"},
        )
    finally:
        doc_a.close()
        if doc_b is not None:
            doc_b.close()

    return {
        "outputs": outputs,
        "metadata": {
            "changed_pages": changed_pages,
            "diff_line_count": len(diff_lines),
            "diff_preview": diff_report[:3000],
        },
        "engine_used": "pymupdf+difflib+pillow",
    }


def extract_pdf_images(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    doc = open_fitz_doc(inputs[0])
    outputs: list[dict[str, Any]] = []
    seen_xrefs: set[int] = set()
    try:
        total = doc.page_count
        for idx in range(total):
            progress(int(15 + (idx / total) * 80), f"Extracting embedded images on page {idx + 1}")
            for img_info in doc[idx].get_images(full=True):
                xref = img_info[0]
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                base = doc.extract_image(xref)
                if not base or not base.get("image"):
                    continue
                ext = base.get("ext", "png")
                outputs.append(
                    {
                        "data": base["image"],
                        "filename": f"embedded_p{idx + 1}_{xref}.{ext}",
                        "mime_type": f"image/{'jpeg' if ext == 'jpg' else ext}",
                    }
                )
    finally:
        doc.close()

    if not outputs:
        raise ValidationError("No embedded raster images found in this PDF.")
    return {"outputs": outputs, "metadata": {"images_extracted": len(outputs)}, "engine_used": "pymupdf"}
