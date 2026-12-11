"""Phase 3 tests: Document, Spreadsheet, File Management, and FFmpeg Audio/Video engines."""

from __future__ import annotations

import io
import json
import subprocess
import tempfile
from pathlib import Path

import docx
import openpyxl
import pytest
from httpx import AsyncClient

from app.core.config import _find_ffmpeg


async def _upload(client: AsyncClient, filename: str, content: bytes, mime: str) -> str:
    resp = await client.post("/api/v1/jobs/upload", files={"files": (filename, content, mime)})
    assert resp.status_code == 200, resp.text
    return resp.json()[0]["id"]


def _make_docx(text: str = "OfficeHub Sample Paragraph") -> bytes:
    d = docx.Document()
    d.add_heading("Heading One", level=1)
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _make_xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales"
    ws.append(["Region", "Revenue", "Units"])
    ws.append(["North", 1000, 10])
    ws.append(["North", 1000, 10])  # duplicate
    ws.append(["South", None, 5])   # missing numeric
    ws2 = wb.create_sheet("Costs")
    ws2.append(["Category", "Amount"])
    ws2.append(["Infra", 400])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_test_mp4() -> bytes:
    exe = _find_ffmpeg()
    assert exe, "FFmpeg (system or imageio-ffmpeg) must be available"
    with tempfile.TemporaryDirectory() as tmpdir:
        out = Path(tmpdir) / "sample.mp4"
        subprocess.run(
            [
                exe,
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc=duration=1.5:size=320x240:rate=15",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:duration=1.5",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(out),
            ],
            check=True,
            capture_output=True,
            timeout=60,
        )
        return out.read_bytes()


@pytest.mark.asyncio
async def test_document_tools_and_template_builders(client: AsyncClient) -> None:
    docx_id = await _upload(
        client,
        "sample.docx",
        _make_docx("Alpha line\nBeta line"),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    docx_b_id = await _upload(
        client,
        "sample_b.docx",
        _make_docx("Alpha line\nGamma line"),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )

    for slug, fids, params in [
        ("docx-viewer", [docx_id], {"action": "view"}),
        ("docx-viewer", [], {"action": "save", "title": "EditedDoc", "html_content": "<h1>Title</h1><p><strong>Bold</strong> text</p>"}),
        ("word-to-txt", [docx_id], {}),
        ("txt-to-word", [], {"text_content": "Paragraph one\nParagraph two"}),
        ("markdown-studio", [], {"markdown_content": "# Hello\n\n**World**", "target_format": "html"}),
        ("markdown-studio", [], {"markdown_content": "# Hello PDF\n\nParagraph", "target_format": "pdf"}),
        ("doc-compare", [docx_id, docx_b_id], {}),
        ("text-utilities", [], {"text_content": "alpha\nbeta\nalpha", "operation": "remove_duplicates"}),
        ("text-utilities", [], {"text_content": "hello world", "operation": "case", "case_mode": "title"}),
        ("text-utilities", [], {"text_content": "foo bar foo", "operation": "find_replace", "find": "foo", "replace": "baz"}),
        ("docx-metadata", [docx_id], {"title": "Updated Title", "author": "QA Bot"}),
        ("resume-builder", [], {"full_name": "Alex QA", "headline": "Architect", "skills": "Python, React"}),
        ("invoice-generator", [], {"invoice_number": "INV-99", "tax_percent": 10, "items": [{"description": "Audit", "qty": 2, "unit_price": 500}]}),
        ("letter-generator", [], {"subject": "Partnership", "body": "Hello team."}),
        ("certificate-generator", [], {"recipient_name": "Alex QA", "certificate_title": "Excellence Award"}),
    ]:
        res = await client.post(f"/api/v1/document/run/{slug}", json={"file_ids": fids, "parameters": params})
        assert res.status_code == 200, f"{slug} HTTP fail: {res.text}"
        assert res.json()["status"] == "completed", f"{slug} job fail: {res.json()}"


@pytest.mark.asyncio
async def test_spreadsheet_tools_pipeline(client: AsyncClient) -> None:
    xlsx_id = await _upload(
        client,
        "data.xlsx",
        _make_xlsx(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    csv_id = await _upload(client, "extra.csv", b"Region,Revenue,Units\nWest,1500,15\n", "text/csv")

    insp = await client.get(f"/api/v1/spreadsheet/inspect/{xlsx_id}")
    assert insp.status_code == 200
    assert insp.json()["sheets"] == ["Sales", "Costs"]
    assert insp.json()["row_count"] == 3

    # Clean duplicates, fill mean, export JSON
    clean_json = await client.post(
        "/api/v1/spreadsheet/run/spreadsheet-studio",
        json={
            "file_ids": [xlsx_id],
            "parameters": {"remove_duplicates": True, "missing_strategy": "fill_mean", "output_format": "json"},
        },
    )
    assert clean_json.json()["status"] == "completed"
    assert clean_json.json()["result_metadata"]["rows_before"] == 3
    assert clean_json.json()["result_metadata"]["rows_after"] == 2
    out_id = clean_json.json()["output_file_ids"][0]
    dl = await client.get(f"/api/v1/jobs/files/{out_id}/download")
    parsed = json.loads(dl.content.decode("utf-8"))
    assert len(parsed) == 2

    # Merge + Split
    merged = await client.post("/api/v1/spreadsheet/run/excel-merge", json={"file_ids": [xlsx_id, csv_id]})
    assert merged.json()["status"] == "completed"

    split = await client.post("/api/v1/spreadsheet/run/excel-split", json={"file_ids": [xlsx_id], "parameters": {"output_format": "csv"}})
    assert split.json()["status"] == "completed"
    assert len(split.json()["output_file_ids"]) == 2


@pytest.mark.asyncio
async def test_file_management_and_temp_sharing(client: AsyncClient) -> None:
    f1 = await _upload(client, "alpha.txt", b"identical content", "text/plain")
    f2 = await _upload(client, "beta.txt", b"identical content", "text/plain")
    f3 = await _upload(client, "gamma.txt", b"unique content", "text/plain")

    # Inspector, duplicate detector, bulk rename, text merge, zip create -> extract
    insp = await client.post("/api/v1/files/run/file-inspector", json={"file_ids": [f1, f3]})
    assert insp.json()["status"] == "completed"
    assert len(insp.json()["result_metadata"]["files"]) == 2

    dups = await client.post("/api/v1/files/run/duplicate-detector", json={"file_ids": [f1, f2, f3]})
    assert dups.json()["result_metadata"]["duplicate_group_count"] == 1

    ren = await client.post("/api/v1/files/run/bulk-rename", json={"file_ids": [f1, f3], "parameters": {"prefix": "doc_"}})
    assert ren.json()["status"] == "completed"

    tmerge = await client.post("/api/v1/files/run/text-merge", json={"file_ids": [f1, f3]})
    assert tmerge.json()["status"] == "completed"

    zcreate = await client.post("/api/v1/files/run/zip-create", json={"file_ids": [f1, f3]})
    assert zcreate.json()["status"] == "completed"
    zip_id = zcreate.json()["output_file_ids"][0]

    zext = await client.post("/api/v1/files/run/zip-extract", json={"file_ids": [zip_id]})
    assert zext.json()["status"] == "completed"
    assert len(zext.json()["output_file_ids"]) == 2

    # Secure temporary share link with password & max_downloads=1
    share = await client.post(
        "/api/v1/files/share",
        json={"file_id": f3, "expires_minutes": 30, "max_downloads": 1, "password": "secret"},
    )
    assert share.status_code == 200
    tok = share.json()["share_token"]

    meta = await client.get(f"/api/v1/files/share/{tok}")
    assert meta.status_code == 200
    assert meta.json()["password_protected"] is True

    bad_pw = await client.post(f"/api/v1/files/share/{tok}/download", json={"password": "wrong"})
    assert bad_pw.status_code == 401

    ok_dl = await client.post(f"/api/v1/files/share/{tok}/download", json={"password": "secret"})
    assert ok_dl.status_code == 200
    assert ok_dl.content == b"unique content"

    exhausted = await client.post(f"/api/v1/files/share/{tok}/download", json={"password": "secret"})
    assert exhausted.status_code == 404


@pytest.mark.asyncio
async def test_ffmpeg_audio_video_pipeline(client: AsyncClient) -> None:
    mp4_bytes = _make_test_mp4()
    vid_id = await _upload(client, "clip.mp4", mp4_bytes, "video/mp4")

    # Extract MP3 -> convert MP3 to WAV
    mp3_res = await client.post("/api/v1/media/run/media-extract-audio", json={"file_ids": [vid_id], "parameters": {"format": "mp3"}})
    assert mp3_res.json()["status"] == "completed"
    mp3_id = mp3_res.json()["output_file_ids"][0]

    wav_res = await client.post("/api/v1/media/run/media-audio-convert", json={"file_ids": [mp3_id], "parameters": {"format": "wav"}})
    assert wav_res.json()["status"] == "completed"

    # Trim, compress, thumbnail, remove audio, resolution, gif roundtrip
    for slug, params in [
        ("media-compress", {"crf": 30}),
        ("media-trim", {"start_time": "0", "end_time": "0.8"}),
        ("media-thumbnail", {"timestamp": "00:00:00.5"}),
        ("media-remove-audio", {}),
        ("media-resolution", {"resolution": "360p"}),
    ]:
        res = await client.post(f"/api/v1/media/run/{slug}", json={"file_ids": [vid_id], "parameters": params})
        assert res.json()["status"] == "completed", f"{slug} fail: {res.json()}"

    gif_res = await client.post("/api/v1/media/run/media-gif", json={"file_ids": [vid_id], "parameters": {"fps": 8, "width": 240}})
    assert gif_res.json()["status"] == "completed"
    gif_id = gif_res.json()["output_file_ids"][0]

    gif2mp4 = await client.post("/api/v1/media/run/media-gif", json={"file_ids": [gif_id]})
    assert gif2mp4.json()["status"] == "completed"
