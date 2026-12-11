# OfficeHub Conversion Limitations & Technical Notes

OfficeHub connects every tool to a real open-source processing engine while clearly disclosing technical boundaries:

1. **Office to PDF (`Word -> PDF`, `PowerPoint -> PDF`, `Excel -> PDF`)**:
   - **High-Fidelity Mode**: When LibreOffice (`soffice`) is present (installed automatically in the Docker image, or optionally installed on Windows), conversions preserve complex fonts, columns, SmartArt, and embedded charts closely.
   - **Fallback Mode (Local Windows without LibreOffice)**: When `soffice` is absent, OfficeHub automatically uses `python-docx`, `python-pptx`, and `openpyxl`/`pandas` paired with `ReportLab`. Headings, paragraphs, tables, and cell values render cleanly, while complex floating shapes, custom Word macros, and animations are simplified.
2. **PDF to PowerPoint (`pdf-to-ppt`) — Marked Experimental**:
   - Reconstructs each PDF page as a visual slide reference alongside extracted editable text frames via `PyMuPDF` + `python-pptx`. Complex multi-layer vector illustrations are preserved visually rather than broken into individual PowerPoint vector shapes.
3. **PDF to Word (`pdf-to-word`) & PDF Tables to Excel (`pdf-tables-to-excel`)**:
   - Digital text-based PDFs convert cleanly via `pdf2docx` and `pdfplumber`. Scanned image-only PDFs should be processed with **OCR Scanned PDF (`pdf-ocr`)** first.
4. **Encrypted PDFs**:
   - OfficeHub **never** bypasses PDF encryption or DRM. Password-protected PDFs must be unlocked using the valid authorized password in **Unlock PDF (`pdf-unlock`)**.
5. **OCR (`pdf-ocr`, `image-ocr`)**:
   - Uses system `Tesseract OCR` when installed, or `rapidocr-onnxruntime` locally. Accuracy depends on scan DPI and contrast.
6. **Image Resolution Enhancer (`image-enhance`)**:
   - Uses classical OpenCV Lanczos upscaling, non-local means denoising, CLAHE contrast adaptation, and unsharp masking rather than generative AI hallucination.
7. **AI Background Remover (`image-bg-remove`)**:
   - Runs `rembg` (`U2Net` ONNX model) locally; first execution downloads open-source model weights (~176 MB) if not cached.
8. **PyMuPDF License Note**:
   - `PyMuPDF` is dual-licensed under **AGPL-3.0 / Artifex Commercial**. Network-hosted deployments using AGPL-3.0 must comply with AGPL-3.0 obligations or obtain a commercial license.
