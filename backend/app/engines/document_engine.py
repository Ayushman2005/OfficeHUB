"""Document viewing, editing, conversion, comparison, text utilities, and template builder engines."""

from __future__ import annotations

import difflib
import io
import re
from pathlib import Path
from typing import Any

import docx
import mammoth
import markdown as md_lib
import nh3
from bs4 import BeautifulSoup
from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xhtml2pdf import pisa

from app.core.exceptions import CorruptedFileError, ValidationError
from app.engines.common import ProgressCb

_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _clean_xml_text(text: str) -> str:
    return _XML_CTRL_RE.sub("", text)


def _esc(text: str) -> str:
    cleaned = _clean_xml_text(text)
    return cleaned.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _deny_external_link(uri: str, _rel: str) -> str:
    """Block external HTTP/file resource fetches in xhtml2pdf while permitting data URIs."""
    if uri.lower().startswith("data:image/"):
        return uri
    return ""


def _safe_slug(value: str, default: str = "document") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_")
    return cleaned or default


def _extract_docx_text(path: Path) -> str:
    try:
        doc = docx.Document(str(path))
    except Exception as exc:
        raise CorruptedFileError("Unable to open DOCX file. Ensure it is a valid Word document.") from exc
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for tbl in doc.tables:
        for row in tbl.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n".join(parts)


def view_or_save_docx(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    action = str(params.get("action", "view"))
    if action == "save":
        title = _clean_xml_text(str(params.get("title", "Document")).strip()) or "Document"
        content_html = _clean_xml_text(str(params.get("html_content", "")).strip())
        content_text = _clean_xml_text(str(params.get("text_content", "")).strip())
        progress(40, "Generating formatted DOCX document")
        doc = docx.Document()
        doc.core_properties.title = title

        if content_html:
            clean_html = nh3.clean(content_html)
            soup = BeautifulSoup(clean_html, "lxml")
            for el in soup.find_all(["h1", "h2", "h3", "p", "li", "blockquote"]):
                txt = el.get_text(" ", strip=True)
                if not txt:
                    continue
                if el.name == "h1":
                    doc.add_heading(txt, level=1)
                elif el.name == "h2":
                    doc.add_heading(txt, level=2)
                elif el.name == "h3":
                    doc.add_heading(txt, level=3)
                elif el.name == "li":
                    doc.add_paragraph(txt, style="List Bullet")
                else:
                    p = doc.add_paragraph()
                    run = p.add_run(txt)
                    if el.find("strong") or el.find("b"):
                        run.bold = True
                    if el.find("em") or el.find("i"):
                        run.italic = True
        elif content_text:
            for line in content_text.splitlines():
                if line.startswith("# "):
                    doc.add_heading(line[2:].strip(), level=1)
                elif line.startswith("## "):
                    doc.add_heading(line[3:].strip(), level=2)
                else:
                    doc.add_paragraph(line)
        else:
            raise ValidationError("Provide content to save as DOCX.")

        buf = io.BytesIO()
        doc.save(buf)
        return {
            "outputs": [
                {
                    "data": buf.getvalue(),
                    "filename": f"{_safe_slug(title)}.docx",
                    "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                }
            ],
            "metadata": {"title": title},
            "engine_used": "python-docx",
        }

    if not inputs:
        raise ValidationError("Upload a DOCX document to view.")
    progress(45, "Converting DOCX to sanitized HTML preview")
    try:
        with inputs[0].open("rb") as fh:
            res = mammoth.convert_to_html(fh)
        clean_html = nh3.clean(res.value)
        plain_text = _extract_docx_text(inputs[0])
    except CorruptedFileError:
        raise
    except Exception as exc:
        raise CorruptedFileError("Failed to parse DOCX content.") from exc

    return {
        "outputs": [{"data": clean_html.encode("utf-8"), "filename": f"{inputs[0].stem}.html", "mime_type": "text/html"}],
        "metadata": {
            "html": clean_html,
            "plain_text": plain_text[:20000],
            "warnings": [w.message for w in res.messages][:10],
        },
        "engine_used": "mammoth+nh3",
    }


def word_to_txt(inputs: list[Path], _params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    if not inputs:
        raise ValidationError("Upload a DOCX document to extract text.")
    progress(45, "Extracting text from Word document")
    txt = _extract_docx_text(inputs[0])
    return {
        "outputs": [{"data": txt.encode("utf-8"), "filename": f"{inputs[0].stem}.txt", "mime_type": "text/plain"}],
        "metadata": {"characters": len(txt), "words": len(txt.split()), "preview": txt[:3000]},
        "engine_used": "python-docx",
    }


def txt_to_word(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    raw_text = str(params.get("text_content", ""))
    if not raw_text and inputs:
        raw_text = inputs[0].read_text(encoding="utf-8", errors="replace")
    raw_text = _clean_xml_text(raw_text)
    if not raw_text.strip():
        raise ValidationError("Provide text or upload a non-empty TXT file.")

    progress(45, "Building DOCX document from plain text")
    doc = docx.Document()
    for block in raw_text.splitlines():
        doc.add_paragraph(block)
    buf = io.BytesIO()
    doc.save(buf)
    stem = inputs[0].stem if inputs else "document"
    return {
        "outputs": [
            {
                "data": buf.getvalue(),
                "filename": f"{stem}.docx",
                "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            }
        ],
        "metadata": {"lines": len(raw_text.splitlines())},
        "engine_used": "python-docx",
    }


def markdown_convert(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    md_text = str(params.get("markdown_content", ""))
    if not md_text and inputs:
        md_text = inputs[0].read_text(encoding="utf-8", errors="replace")
    if not md_text.strip():
        raise ValidationError("Provide Markdown text or upload a .md file.")

    target = str(params.get("target_format", "pdf")).lower()
    if target not in {"html", "pdf"}:
        raise ValidationError("Unsupported target format. Choose 'html' or 'pdf'.")
    progress(35, "Rendering Markdown")
    raw_html = md_lib.markdown(_clean_xml_text(md_text), extensions=["tables", "fenced_code", "toc"])
    safe_html = nh3.clean(raw_html, url_schemes={"http", "https", "mailto"})
    full_html = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<style>body{font-family:Helvetica,Arial,sans-serif;line-height:1.55;color:#0f172a;padding:24px}"
        "table{border-collapse:collapse;width:100%}th,td{border:1px solid #cbd5e1;padding:6px 8px;text-align:left}"
        "code,pre{background:#f1f5f9;padding:2px 4px;border-radius:4px}</style></head>"
        f"<body>{safe_html}</body></html>"
    )

    if target == "html":
        return {
            "outputs": [{"data": full_html.encode("utf-8"), "filename": "markdown_export.html", "mime_type": "text/html"}],
            "metadata": {"html": safe_html},
            "engine_used": "markdown+nh3",
        }

    out = io.BytesIO()
    status = pisa.CreatePDF(full_html, dest=out, link_callback=_deny_external_link)
    if status.err:
        raise ValidationError("Failed converting Markdown to PDF.")
    return {
        "outputs": [{"data": out.getvalue(), "filename": "markdown_export.pdf", "mime_type": "application/pdf"}],
        "metadata": {"html": safe_html},
        "engine_used": "markdown+xhtml2pdf",
    }


def compare_documents(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    text_a = str(params.get("text_a", ""))
    text_b = str(params.get("text_b", ""))
    name_a = "Document A"
    name_b = "Document B"

    if len(inputs) >= 1 and not text_a:
        name_a = inputs[0].name
        text_a = _extract_docx_text(inputs[0]) if inputs[0].suffix.lower() == ".docx" else inputs[0].read_text(encoding="utf-8", errors="replace")
    if len(inputs) >= 2:
        name_b = inputs[1].name
        text_b = _extract_docx_text(inputs[1]) if inputs[1].suffix.lower() == ".docx" else inputs[1].read_text(encoding="utf-8", errors="replace")

    if not text_a and not text_b:
        raise ValidationError("Upload two documents or paste both texts to compare.")

    progress(50, "Computing line-by-line document diff")
    lines_a = text_a.splitlines()
    lines_b = text_b.splitlines()
    diff = list(difflib.unified_diff(lines_a, lines_b, fromfile=name_a, tofile=name_b, lineterm=""))
    report = "\n".join(diff) or "Documents are identical."
    additions = sum(1 for line in diff if line.startswith("+") and not line.startswith("+++"))
    deletions = sum(1 for line in diff if line.startswith("-") and not line.startswith("---"))

    return {
        "outputs": [{"data": report.encode("utf-8"), "filename": "document_diff.txt", "mime_type": "text/plain"}],
        "metadata": {"additions": additions, "deletions": deletions, "diff_text": report[:12000]},
        "engine_used": "difflib",
    }


def text_utilities(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    text = str(params.get("text_content", ""))
    if not text and inputs:
        text = inputs[0].read_text(encoding="utf-8", errors="replace")
    if text is None:
        text = ""

    op = str(params.get("operation", "analyze"))
    progress(45, f"Running text utility: {op}")
    transformed = text

    if op == "remove_duplicates":
        seen: set[str] = set()
        out_lines: list[str] = []
        for line in text.splitlines():
            key = line.strip() if bool(params.get("ignore_whitespace", True)) else line
            if key not in seen:
                seen.add(key)
                out_lines.append(line)
        transformed = "\n".join(out_lines)
    elif op == "case":
        case_mode = str(params.get("case_mode", "title"))
        if case_mode == "upper":
            transformed = text.upper()
        elif case_mode == "lower":
            transformed = text.lower()
        elif case_mode == "title":
            transformed = text.title()
        elif case_mode == "sentence":
            transformed = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text.lower())
        elif case_mode == "snake":
            transformed = re.sub(r"[\s\-]+", "_", text.strip().lower())
    elif op == "find_replace":
        find_str = str(params.get("find", ""))
        rep_str = str(params.get("replace", ""))
        if not find_str:
            raise ValidationError("Enter text to find.")
        if bool(params.get("regex", False)):
            if len(find_str) > 500:
                raise ValidationError("Regex pattern exceeds maximum length of 500 characters.")
            try:
                compiled = re.compile(find_str)
            except re.error as exc:
                raise ValidationError(f"Invalid regular expression: {exc}") from exc
            transformed = compiled.sub(rep_str, text)
        else:
            transformed = text.replace(find_str, rep_str)
    elif op == "format":
        lines = [re.sub(r"[ \t]+", " ", ln.strip()) for ln in text.splitlines()]
        if bool(params.get("remove_empty_lines", True)):
            lines = [ln for ln in lines if ln]
        transformed = "\n".join(lines)

    words = len(transformed.split())
    chars = len(transformed)
    chars_no_spaces = len(transformed.replace(" ", "").replace("\n", "").replace("\t", ""))
    lines_cnt = len(transformed.splitlines()) if transformed else 0

    return {
        "outputs": [{"data": transformed.encode("utf-8"), "filename": "text_output.txt", "mime_type": "text/plain"}],
        "metadata": {
            "result_text": transformed,
            "stats": {
                "words": words,
                "characters": chars,
                "characters_no_spaces": chars_no_spaces,
                "lines": lines_cnt,
            },
        },
        "engine_used": "python-text",
    }


def docx_metadata(inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    if not inputs:
        raise ValidationError("Upload a DOCX document to inspect metadata.")
    progress(45, "Reading and updating DOCX core properties")
    try:
        doc = docx.Document(str(inputs[0]))
    except Exception as exc:
        raise CorruptedFileError("Unable to open DOCX document.") from exc

    cp = doc.core_properties
    prev = {
        "title": cp.title or "",
        "author": cp.author or "",
        "subject": cp.subject or "",
        "keywords": cp.keywords or "",
        "category": cp.category or "",
        "comments": cp.comments or "",
    }
    if "title" in params and params["title"] is not None:
        cp.title = _clean_xml_text(str(params["title"]))
    if "author" in params and params["author"] is not None:
        cp.author = _clean_xml_text(str(params["author"]))
    if "subject" in params and params["subject"] is not None:
        cp.subject = _clean_xml_text(str(params["subject"]))
    if "keywords" in params and params["keywords"] is not None:
        cp.keywords = _clean_xml_text(str(params["keywords"]))
    if "comments" in params and params["comments"] is not None:
        cp.comments = _clean_xml_text(str(params["comments"]))

    buf = io.BytesIO()
    doc.save(buf)
    updated = {
        "title": cp.title or "",
        "author": cp.author or "",
        "subject": cp.subject or "",
        "keywords": cp.keywords or "",
        "comments": cp.comments or "",
    }
    return {
        "outputs": [
            {
                "data": buf.getvalue(),
                "filename": f"{inputs[0].stem}_metadata.docx",
                "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            }
        ],
        "metadata": {"previous": prev, "updated": updated},
        "engine_used": "python-docx",
    }


def build_resume(_inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    name = str(params.get("full_name", "Alex Morgan")).strip() or "Alex Morgan"
    headline = str(params.get("headline", "Senior Software Engineer")).strip()
    contact = str(params.get("contact", "alex@example.com · (555) 123-4567 · San Francisco, CA")).strip()
    summary = str(params.get("summary", "")).strip()
    experience = str(params.get("experience", "")).strip()
    education = str(params.get("education", "")).strip()
    skills = str(params.get("skills", "")).strip()

    progress(45, "Generating Resume in PDF and DOCX")
    # PDF via ReportLab
    pdf_buf = io.BytesIO()
    pdf = SimpleDocTemplate(pdf_buf, pagesize=letter, topMargin=42, bottomMargin=42, leftMargin=48, rightMargin=48)
    styles = getSampleStyleSheet()
    h_name = ParagraphStyle("RName", parent=styles["Heading1"], fontSize=20, textColor=colors.HexColor("#1e1b4b"), spaceAfter=4)
    h_sec = ParagraphStyle("RSec", parent=styles["Heading2"], fontSize=12, textColor=colors.HexColor("#4f46e5"), spaceBefore=10, spaceAfter=4)
    story: list[Any] = [
        Paragraph(_esc(name), h_name),
        Paragraph(f"<b>{_esc(headline)}</b>", styles["BodyText"]),
        Paragraph(_esc(contact), styles["BodyText"]),
        Spacer(1, 8),
    ]
    for sec_title, body in [("Summary", summary), ("Experience", experience), ("Education", education), ("Skills", skills)]:
        if body:
            story.append(Paragraph(sec_title.upper(), h_sec))
            for line in body.splitlines():
                if line.strip():
                    story.append(Paragraph(_esc(line), styles["BodyText"]))
                    story.append(Spacer(1, 3))
    pdf.build(story)

    # DOCX via python-docx
    wdoc = docx.Document()
    wdoc.add_heading(_clean_xml_text(name), level=0)
    wdoc.add_paragraph(_clean_xml_text(f"{headline}\n{contact}"))
    for sec_title, body in [("Summary", summary), ("Experience", experience), ("Education", education), ("Skills", skills)]:
        if body:
            wdoc.add_heading(sec_title, level=1)
            for line in body.splitlines():
                if line.strip():
                    wdoc.add_paragraph(_clean_xml_text(line))
    doc_buf = io.BytesIO()
    wdoc.save(doc_buf)

    slug_name = _safe_slug(name, "resume")
    return {
        "outputs": [
            {"data": pdf_buf.getvalue(), "filename": f"{slug_name}_resume.pdf", "mime_type": "application/pdf"},
            {
                "data": doc_buf.getvalue(),
                "filename": f"{slug_name}_resume.docx",
                "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            },
        ],
        "metadata": {"full_name": name},
        "engine_used": "reportlab+python-docx",
    }


def build_invoice(_inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    invoice_no = _clean_xml_text(str(params.get("invoice_number", "INV-2026-001")).strip()) or "INV-2026-001"
    safe_inv = _safe_slug(invoice_no, "invoice")
    sender = _clean_xml_text(str(params.get("sender", "OfficeHub Studio LLC")).strip())
    client_name = _clean_xml_text(str(params.get("client", "Acme Corporation")).strip())
    currency = _clean_xml_text(str(params.get("currency", "$")).strip()) or "$"
    try:
        tax_rate = float(params.get("tax_percent", 0.0))
    except (TypeError, ValueError) as exc:
        raise ValidationError("Tax percentage must be a valid number.") from exc
    if tax_rate < 0 or tax_rate > 100:
        raise ValidationError("Tax percentage must be between 0 and 100.")
    notes = _clean_xml_text(str(params.get("notes", "Thank you for your business.")).strip())
    items = params.get("items") or [{"description": "Consulting Services", "qty": 10, "unit_price": 150.0}]
    if not isinstance(items, list) or not items:
        raise ValidationError("Invoice must contain at least one line item.")
    if len(items) > 200:
        raise ValidationError("Invoice cannot exceed 200 line items.")

    progress(45, "Generating itemized Invoice PDF & DOCX")
    styles = getSampleStyleSheet()
    pdf_rows: list[list[Any]] = [["Description", "Qty", "Unit Price", "Line Total"]]
    docx_rows: list[list[str]] = [["Description", "Qty", "Unit Price", "Line Total"]]
    subtotal = 0.0
    for item in items:
        if not isinstance(item, dict):
            raise ValidationError("Each invoice item must be an object.")
        desc = _clean_xml_text(str(item.get("description", "Item")))
        try:
            qty = float(item.get("qty", 1))
            price = float(item.get("unit_price", 0))
        except (TypeError, ValueError) as exc:
            raise ValidationError("Item quantity and unit price must be valid numbers.") from exc
        if qty < 0 or price < 0:
            raise ValidationError("Item quantity and unit price cannot be negative.")
        line_total = qty * price
        subtotal += line_total
        qty_s = f"{qty:g}"
        price_s = f"{currency}{price:,.2f}"
        total_s = f"{currency}{line_total:,.2f}"
        pdf_rows.append([Paragraph(_esc(desc), styles["BodyText"]), qty_s, price_s, total_s])
        docx_rows.append([desc, qty_s, price_s, total_s])

    tax_amt = subtotal * (tax_rate / 100.0)
    grand_total = subtotal + tax_amt
    pdf_rows.append(["", "", "Subtotal", f"{currency}{subtotal:,.2f}"])
    docx_rows.append(["", "", "Subtotal", f"{currency}{subtotal:,.2f}"])
    if tax_rate > 0:
        pdf_rows.append(["", "", f"Tax ({tax_rate:g}%)", f"{currency}{tax_amt:,.2f}"])
        docx_rows.append(["", "", f"Tax ({tax_rate:g}%)", f"{currency}{tax_amt:,.2f}"])
    pdf_rows.append(["", "", "TOTAL", f"{currency}{grand_total:,.2f}"])
    docx_rows.append(["", "", "TOTAL", f"{currency}{grand_total:,.2f}"])

    pdf_buf = io.BytesIO()
    pdf = SimpleDocTemplate(pdf_buf, pagesize=letter, topMargin=48, bottomMargin=48)
    tbl = Table(pdf_rows, colWidths=[3.2 * inch, 0.8 * inch, 1.3 * inch, 1.3 * inch])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#4f46e5")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, len(items)), 0.5, colors.HexColor("#cbd5e1")),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story = [
        Paragraph(f"INVOICE { _esc(invoice_no) }", styles["Title"]),
        Paragraph(f"<b>From:</b> {_esc(sender)}<br/><b>Bill To:</b> {_esc(client_name)}", styles["BodyText"]),
        Spacer(1, 14),
        tbl,
        Spacer(1, 18),
        Paragraph(_esc(notes), styles["BodyText"]),
    ]
    pdf.build(story)

    wdoc = docx.Document()
    wdoc.add_heading(f"Invoice {invoice_no}", level=0)
    wdoc.add_paragraph(f"From: {sender}\nBill To: {client_name}")
    wt = wdoc.add_table(rows=len(docx_rows), cols=4)
    for r_idx, r in enumerate(docx_rows):
        for c_idx, val in enumerate(r):
            wt.cell(r_idx, c_idx).text = val
    wdoc.add_paragraph(f"\n{notes}")
    doc_buf = io.BytesIO()
    wdoc.save(doc_buf)

    return {
        "outputs": [
            {"data": pdf_buf.getvalue(), "filename": f"{safe_inv}.pdf", "mime_type": "application/pdf"},
            {
                "data": doc_buf.getvalue(),
                "filename": f"{safe_inv}.docx",
                "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            },
        ],
        "metadata": {"invoice_number": invoice_no, "subtotal": round(subtotal, 2), "total": round(grand_total, 2)},
        "engine_used": "reportlab+python-docx",
    }


def build_letter(_inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    sender = _clean_xml_text(str(params.get("sender", "Alex Morgan\n123 Market St")).strip())
    recipient = _clean_xml_text(str(params.get("recipient", "Hiring Manager\nAcme Corp")).strip())
    subject = _clean_xml_text(str(params.get("subject", "Application for Senior Role")).strip())
    salutation = _clean_xml_text(str(params.get("salutation", "Dear Hiring Team,")).strip())
    body = _clean_xml_text(str(params.get("body", "Thank you for considering my application.")).strip())
    sign_off = _clean_xml_text(str(params.get("sign_off", "Sincerely,\nAlex Morgan")).strip())

    progress(45, "Generating formal letter PDF & DOCX")
    pdf_buf = io.BytesIO()
    pdf = SimpleDocTemplate(pdf_buf, pagesize=letter, topMargin=56, bottomMargin=56, leftMargin=56, rightMargin=56)
    styles = getSampleStyleSheet()
    story: list[Any] = []
    for block in (sender, recipient, f"Subject: {subject}", salutation, body, sign_off):
        if block:
            for line in block.splitlines():
                story.append(Paragraph(_esc(line), styles["BodyText"]))
            story.append(Spacer(1, 12))
    pdf.build(story)

    wdoc = docx.Document()
    for block in (sender, recipient, f"Subject: {subject}", salutation, body, sign_off):
        if block:
            wdoc.add_paragraph(block)
    doc_buf = io.BytesIO()
    wdoc.save(doc_buf)

    return {
        "outputs": [
            {"data": pdf_buf.getvalue(), "filename": "formal_letter.pdf", "mime_type": "application/pdf"},
            {
                "data": doc_buf.getvalue(),
                "filename": "formal_letter.docx",
                "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            },
        ],
        "metadata": {"subject": subject},
        "engine_used": "reportlab+python-docx",
    }


def build_certificate(_inputs: list[Path], params: dict[str, Any], progress: ProgressCb) -> dict[str, Any]:
    recipient = _clean_xml_text(str(params.get("recipient_name", "Alex Morgan")).strip()) or "Recipient"
    title = _clean_xml_text(str(params.get("certificate_title", "Certificate of Achievement")).strip()) or "Certificate of Achievement"
    course = _clean_xml_text(str(params.get("description", "For successfully completing the Advanced Productivity Workshop")).strip())
    issuer = _clean_xml_text(str(params.get("issuer", "OfficeHub Academy")).strip())
    issue_date = _clean_xml_text(str(params.get("issue_date", "December 2026")).strip())

    progress(50, "Rendering landscape Certificate PDF")
    buf = io.BytesIO()
    page_w, page_h = landscape(letter)
    c = canvas.Canvas(buf, pagesize=landscape(letter))
    c.setStrokeColor(colors.HexColor("#4f46e5"))
    c.setLineWidth(6)
    c.rect(28, 28, page_w - 56, page_h - 56)
    c.setStrokeColor(colors.HexColor("#a5b4fc"))
    c.setLineWidth(2)
    c.rect(40, 40, page_w - 80, page_h - 80)

    c.setFillColor(colors.HexColor("#1e1b4b"))
    c.setFont("Helvetica-Bold", 34)
    c.drawCentredString(page_w / 2, page_h - 140, title.upper())

    c.setFillColor(colors.HexColor("#475569"))
    c.setFont("Helvetica", 15)
    c.drawCentredString(page_w / 2, page_h - 195, "This certificate is proudly presented to")

    c.setFillColor(colors.HexColor("#4f46e5"))
    c.setFont("Times-BoldItalic", 36)
    c.drawCentredString(page_w / 2, page_h - 255, recipient)

    c.setFillColor(colors.HexColor("#334155"))
    c.setFont("Helvetica", 14)
    c.drawCentredString(page_w / 2, page_h - 315, course[:100])

    c.setFont("Helvetica-Bold", 12)
    c.drawString(110, 110, issuer)
    c.drawRightString(page_w - 110, 110, issue_date)
    c.setLineWidth(1)
    c.line(95, 130, 260, 130)
    c.line(page_w - 260, 130, page_w - 95, 130)
    c.save()

    return {
        "outputs": [{"data": buf.getvalue(), "filename": "certificate.pdf", "mime_type": "application/pdf"}],
        "metadata": {"recipient_name": recipient, "title": title},
        "engine_used": "reportlab",
    }
