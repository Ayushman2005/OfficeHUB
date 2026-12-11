"""Phase 2 tests: comprehensive verification of PDF and Image tools, plus encrypted/corrupted edge cases."""

from __future__ import annotations

import io

import docx
import openpyxl
import pymupdf as fitz
import pytest
from httpx import AsyncClient
from PIL import Image, ImageDraw
from pptx import Presentation


def _make_sample_pdf(text: str = "Hello OfficeHub SecretToken123", pages: int = 2) -> bytes:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"{text} Page {i + 1}", fontsize=16)
    return doc.tobytes()


def _make_pdf_with_image() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    img = Image.new("RGB", (120, 80), (79, 70, 229))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    page.insert_image(fitz.Rect(72, 72, 192, 152), stream=buf.getvalue())
    page.insert_text((72, 200), "Image PDF sample", fontsize=14)
    return doc.tobytes()


def _make_pdf_with_table() -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter)
    t = Table([["Item", "Qty", "Price"], ["Desk", "2", "300"], ["Chair", "4", "150"]])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 1, colors.black)]))
    doc.build([t])
    return buf.getvalue()


def _make_sample_png(width: int = 240, height: int = 160, color: tuple[int, int, int] = (37, 99, 235)) -> bytes:
    img = Image.new("RGB", (width, height), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def _upload(client: AsyncClient, filename: str, content: bytes, mime: str) -> str:
    resp = await client.post("/api/v1/jobs/upload", files={"files": (filename, content, mime)})
    assert resp.status_code == 200, resp.text
    return resp.json()[0]["id"]


@pytest.mark.asyncio
async def test_pdf_organization_security_and_optimization(client: AsyncClient) -> None:
    pdf_a = await _upload(client, "a.pdf", _make_sample_pdf("DocA SecretSSN999", 2), "application/pdf")
    pdf_b = await _upload(client, "b.pdf", _make_sample_pdf("DocB", 1), "application/pdf")

    # Merge
    merged = await client.post("/api/v1/pdf/run/pdf-merge", json={"file_ids": [pdf_a, pdf_b]})
    assert merged.status_code == 200
    assert merged.json()["result_metadata"]["page_count"] == 3
    merged_id = merged.json()["output_file_ids"][0]

    # Split + ZIP download
    split = await client.post("/api/v1/pdf/run/pdf-split", json={"file_ids": [merged_id], "parameters": {"mode": "every_page"}})
    assert split.status_code == 200
    assert len(split.json()["output_file_ids"]) == 3
    zip_resp = await client.get(f"/api/v1/jobs/{split.json()['id']}/download-zip")
    assert zip_resp.status_code == 200
    assert zip_resp.headers["content-type"] == "application/zip"

    # Extract, Delete, Reorder, Rotate, Duplicate, Crop
    for slug, params in [
        ("pdf-extract", {"pages": "1-2"}),
        ("pdf-delete", {"pages": "2"}),
        ("pdf-reorder", {"order": [3, 1, 2]}),
        ("pdf-rotate", {"angle": 90, "pages": "1"}),
        ("pdf-duplicate", {"pages": "1", "copies": 1}),
        ("pdf-crop", {"left": 10, "right": 10, "top": 10, "bottom": 10}),
        ("pdf-watermark", {"text": "DRAFT", "opacity": 0.3}),
        ("pdf-page-numbers", {"position": "bottom-center"}),
        ("pdf-metadata", {"title": "Quarterly Report", "author": "OfficeHub QA"}),
        ("pdf-sign", {"typed_signature": "Approved QA", "page": 1}),
    ]:
        r = await client.post(f"/api/v1/pdf/run/{slug}", json={"file_ids": [merged_id], "parameters": params})
        assert r.status_code == 200, f"{slug} failed: {r.text}"
        assert r.json()["status"] == "completed"

    # Permanent Redaction check
    red = await client.post(
        "/api/v1/pdf/run/pdf-redact",
        json={"file_ids": [pdf_a], "parameters": {"terms": ["SecretSSN999"]}},
    )
    assert red.status_code == 200
    red_id = red.json()["output_file_ids"][0]
    dl_red = await client.get(f"/api/v1/jobs/files/{red_id}/download")
    doc_red = fitz.open(stream=dl_red.content, filetype="pdf")
    extracted_after = doc_red[0].get_text("text")
    doc_red.close()
    assert "SecretSSN999" not in extracted_after

    # Compress + Repair
    img_pdf = await _upload(client, "img.pdf", _make_pdf_with_image(), "application/pdf")
    comp = await client.post("/api/v1/pdf/run/pdf-compress", json={"file_ids": [img_pdf], "parameters": {"level": "high"}})
    assert comp.status_code == 200
    assert comp.json()["status"] == "completed"

    rep = await client.post("/api/v1/pdf/run/pdf-repair", json={"file_ids": [pdf_a]})
    assert rep.status_code == 200

    # Protect -> Unlock wrong password fails -> Unlock valid password succeeds
    prot = await client.post("/api/v1/pdf/run/pdf-protect", json={"file_ids": [pdf_a], "parameters": {"password": "mysecret"}})
    assert prot.status_code == 200
    prot_id = prot.json()["output_file_ids"][0]

    # Trying to merge an encrypted PDF surfaces ENCRYPTED_DOCUMENT error cleanly
    enc_fail = await client.post("/api/v1/pdf/run/pdf-rotate", json={"file_ids": [prot_id], "parameters": {"angle": 90}})
    assert enc_fail.status_code == 200
    assert enc_fail.json()["status"] == "failed"
    assert enc_fail.json()["error_code"] == "ENCRYPTED_DOCUMENT"

    bad_unlock = await client.post("/api/v1/pdf/run/pdf-unlock", json={"file_ids": [prot_id], "parameters": {"password": "wrong"}})
    assert bad_unlock.json()["status"] == "failed"
    assert bad_unlock.json()["error_code"] == "ENCRYPTED_DOCUMENT"

    good_unlock = await client.post("/api/v1/pdf/run/pdf-unlock", json={"file_ids": [prot_id], "parameters": {"password": "mysecret"}})
    assert good_unlock.json()["status"] == "completed"


@pytest.mark.asyncio
async def test_pdf_conversions_advanced_and_corrupt_handling(client: AsyncClient) -> None:
    pdf_id = await _upload(client, "sample.pdf", _make_sample_pdf("Invoice Alpha 2026", 1), "application/pdf")
    pdf_b_id = await _upload(client, "sample_b.pdf", _make_sample_pdf("Invoice Beta 2026", 1), "application/pdf")
    img_pdf_id = await _upload(client, "embedded.pdf", _make_pdf_with_image(), "application/pdf")
    table_pdf_id = await _upload(client, "tables.pdf", _make_pdf_with_table(), "application/pdf")

    # DOCX -> PDF
    d = docx.Document()
    d.add_heading("OfficeHub Word Test", level=1)
    d.add_paragraph("Body paragraph content.")
    dbuf = io.BytesIO()
    d.save(dbuf)
    docx_id = await _upload(
        client, "doc.docx", dbuf.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    w2p = await client.post("/api/v1/pdf/run/word-to-pdf", json={"file_ids": [docx_id]})
    assert w2p.json()["status"] == "completed"

    # PPTX -> PDF
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Slide Deck Title"
    pbuf = io.BytesIO()
    prs.save(pbuf)
    pptx_id = await _upload(
        client, "deck.pptx", pbuf.getvalue(), "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    )
    p2p = await client.post("/api/v1/pdf/run/ppt-to-pdf", json={"file_ids": [pptx_id]})
    assert p2p.json()["status"] == "completed"

    # XLSX -> PDF
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Col1", "Col2"])
    ws.append(["Val1", 42])
    xbuf = io.BytesIO()
    wb.save(xbuf)
    xlsx_id = await _upload(
        client, "sheet.xlsx", xbuf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    e2p = await client.post("/api/v1/pdf/run/excel-to-pdf", json={"file_ids": [xlsx_id]})
    assert e2p.json()["status"] == "completed"

    # PDF -> Word, PDF -> PPT, PDF Tables -> Excel, PDF -> JPG/PNG/Text, Search, Annotate, Extract Images, Compare
    for slug, fids, params in [
        ("pdf-to-word", [pdf_id], {}),
        ("pdf-to-ppt", [pdf_id], {}),
        ("pdf-tables-to-excel", [table_pdf_id], {}),
        ("pdf-to-jpg", [pdf_id], {"dpi": 96}),
        ("pdf-to-png", [pdf_id], {"dpi": 96}),
        ("pdf-to-text", [pdf_id], {}),
        ("pdf-search", [pdf_id], {"query": "Alpha"}),
        ("pdf-annotate", [pdf_id], {"highlight_terms": "Invoice"}),
        ("pdf-extract-images", [img_pdf_id], {}),
        ("pdf-compare", [pdf_id, pdf_b_id], {}),
        ("html-to-pdf", [], {"html_content": "<h1>Report</h1><p>Generated by OfficeHub</p>"}),
        ("text-to-pdf", [], {"text_content": "Line one\nLine two"}),
    ]:
        res = await client.post(f"/api/v1/pdf/run/{slug}", json={"file_ids": fids, "parameters": params})
        assert res.status_code == 200
        assert res.json()["status"] == "completed", f"{slug} error: {res.json()}"

    # Inspect + thumbnail endpoints
    insp = await client.get(f"/api/v1/pdf/inspect/{pdf_id}")
    assert insp.status_code == 200
    assert insp.json()["page_count"] == 1
    thumb = await client.get(f"/api/v1/pdf/thumbnail/{pdf_id}/1")
    assert thumb.status_code == 200
    assert thumb.headers["content-type"] == "image/png"

    # Corrupted PDF error handling
    corrupt_id = await _upload(client, "corrupt.pdf", b"%PDF-1.7\ngarbage-corrupted-bytes", "application/pdf")
    corrupt_res = await client.post("/api/v1/pdf/run/pdf-to-text", json={"file_ids": [corrupt_id]})
    assert corrupt_res.status_code == 200
    assert corrupt_res.json()["status"] == "failed"
    assert corrupt_res.json()["error_code"] == "CORRUPTED_FILE"


@pytest.mark.asyncio
async def test_image_tools_pipeline_ocr_qr_and_errors(client: AsyncClient) -> None:
    png_id = await _upload(client, "photo.png", _make_sample_png(300, 200), "image/png")
    png2_id = await _upload(client, "photo2.png", _make_sample_png(300, 200, (16, 185, 129)), "image/png")

    svg_bytes = b'<svg xmlns="http://www.w3.org/2000/svg" width="120" height="120"><rect width="120" height="120" fill="#4f46e5"/></svg>'
    svg_id = await _upload(client, "icon.svg", svg_bytes, "image/svg+xml")

    for slug, fids, params in [
        ("image-convert", [png_id], {"target_format": "webp", "quality": 85}),
        ("svg-to-png", [svg_id], {}),
        ("ico-generator", [png_id], {}),
        ("image-crop", [png_id], {"x": 10, "y": 10, "width": 100, "height": 100}),
        ("image-resize", [png_id], {"width": 150, "height": 100}),
        ("image-rotate-flip", [png_id], {"angle": 90, "flip_horizontal": True}),
        ("image-adjust", [png_id], {"brightness": 1.2, "contrast": 1.1, "filter": "sepia"}),
        ("image-watermark", [png_id], {"text": "SAMPLE"}),
        ("image-rounded", [png_id], {"radius": 24}),
        ("image-compress", [png_id], {"quality": 70, "target_format": "jpeg"}),
        ("image-compress", [png_id], {"target_format": "jpeg", "target_size_kb": 15}),
        ("image-exif", [png_id], {"strip_exif": True}),
        ("passport-photo", [png_id], {"preset": "us_2x2", "printable_sheet": True}),
        ("color-palette", [png_id], {"count": 4}),
        ("image-collage", [png_id, png2_id], {"columns": 2}),
        ("signature-bg-remover", [png_id], {"sensitivity": 15}),
        ("image-enhance", [png_id], {"scale": 2, "denoise": False}),
        ("barcode-generator", [], {"barcode_type": "code128", "value": "OH12345"}),
    ]:
        res = await client.post(f"/api/v1/image/run/{slug}", json={"file_ids": fids, "parameters": params})
        assert res.status_code == 200
        assert res.json()["status"] == "completed", f"{slug} error: {res.json()}"

    # QR generate -> scan roundtrip
    qr_gen = await client.post(
        "/api/v1/image/run/qr-generator",
        json={"file_ids": [], "parameters": {"data": "https://officehub.example/verify"}},
    )
    assert qr_gen.json()["status"] == "completed"
    qr_file_id = qr_gen.json()["output_file_ids"][0]
    qr_scan = await client.post("/api/v1/image/run/qr-scanner", json={"file_ids": [qr_file_id]})
    assert qr_scan.json()["status"] == "completed"
    assert "https://officehub.example/verify" in qr_scan.json()["result_metadata"]["decoded"]

    # Image OCR on clean synthetic text image
    ocr_img = Image.new("RGB", (480, 120), (255, 255, 255))
    draw = ImageDraw.Draw(ocr_img)
    draw.text((24, 38), "OFFICEHUB 2026", fill=(0, 0, 0))
    obuf = io.BytesIO()
    ocr_img.save(obuf, format="PNG")
    ocr_img_id = await _upload(client, "ocr_sample.png", obuf.getvalue(), "image/png")
    ocr_res = await client.post("/api/v1/image/run/image-ocr", json={"file_ids": [ocr_img_id]})
    assert ocr_res.json()["status"] == "completed"

    # Images to PDF
    i2p = await client.post("/api/v1/pdf/run/png-to-pdf", json={"file_ids": [png_id, png2_id]})
    assert i2p.json()["status"] == "completed"
    assert i2p.json()["result_metadata"]["page_count"] == 2
