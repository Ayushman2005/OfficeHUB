"""Canonical tool registry covering every OfficeHub category, extensions, limitations, and recommendations."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.files import ToolConfig


@dataclass(frozen=True)
class ToolDefinition:
    """Declarative metadata for a single OfficeHub tool."""

    slug: str
    category: str
    name: str
    description: str
    accepted_extensions: tuple[str, ...] = ()
    supports_batch: bool = False
    supports_client_local: bool = False
    guest_allowed: bool = True
    experimental: bool = False
    limitation_note: str | None = None
    related_slugs: tuple[str, ...] = field(default_factory=tuple)


TOOL_CATALOG: tuple[ToolDefinition, ...] = (
    # --- PDF Organization ---
    ToolDefinition("pdf-merge", "pdf", "Merge PDF", "Combine multiple PDF documents into a single file in custom order.", (".pdf",), True, False, True, False, None, ("pdf-split", "pdf-reorder", "pdf-compress")),
    ToolDefinition("pdf-split", "pdf", "Split PDF", "Split a PDF by page ranges or into individual pages.", (".pdf",), False, False, True, False, None, ("pdf-extract", "pdf-merge", "pdf-delete")),
    ToolDefinition("pdf-extract", "pdf", "Extract PDF Pages", "Extract selected pages into a new PDF document.", (".pdf",), False, False, True, False, None, ("pdf-split", "pdf-delete")),
    ToolDefinition("pdf-delete", "pdf", "Delete PDF Pages", "Remove unwanted pages from a PDF document.", (".pdf",), False, False, True, False, None, ("pdf-extract", "pdf-reorder")),
    ToolDefinition("pdf-reorder", "pdf", "Reorder PDF Pages", "Drag and drop page thumbnails to rearrange PDF page order.", (".pdf",), False, False, True, False, None, ("pdf-rotate", "pdf-merge")),
    ToolDefinition("pdf-rotate", "pdf", "Rotate PDF Pages", "Rotate individual or all PDF pages by 90°, 180°, or 270°.", (".pdf",), False, False, True, False, None, ("pdf-reorder", "pdf-crop")),
    ToolDefinition("pdf-duplicate", "pdf", "Duplicate PDF Pages", "Clone specified pages within a PDF document.", (".pdf",), False, False, True, False, None, ("pdf-reorder", "pdf-merge")),
    ToolDefinition("pdf-crop", "pdf", "Crop PDF", "Trim margins or set custom crop boxes on PDF pages.", (".pdf",), False, False, True, False, None, ("pdf-rotate", "pdf-compress")),

    # --- PDF Conversion ---
    ToolDefinition("pdf-to-word", "pdf", "PDF to Word", "Convert PDF documents into editable DOCX files.", (".pdf",), False, False, True, False, "Complex multi-column layouts or scanned PDFs without OCR may shift slightly.", ("word-to-pdf", "pdf-ocr")),
    ToolDefinition("word-to-pdf", "pdf", "Word to PDF", "Convert DOCX documents into formatted PDF files.", (".docx",), False, False, True, False, "Uses LibreOffice Headless when installed; otherwise uses built-in Python DOCX-to-ReportLab renderer.", ("pdf-to-word", "pdf-compress")),
    ToolDefinition("pdf-to-ppt", "pdf", "PDF to PowerPoint", "Convert PDF pages into editable PPTX slides.", (".pdf",), False, False, True, True, "Experimental: reconstructs text blocks and page visuals onto PPTX slides.", ("ppt-to-pdf", "pdf-to-jpg")),
    ToolDefinition("ppt-to-pdf", "pdf", "PowerPoint to PDF", "Convert PPTX slide decks to PDF.", (".pptx",), False, False, True, False, "Uses LibreOffice Headless when installed; otherwise renders shapes and slide text via ReportLab.", ("pdf-to-ppt", "pdf-compress")),
    ToolDefinition("excel-to-pdf", "pdf", "Excel to PDF", "Export XLSX/CSV spreadsheets into printable multi-page PDF tables.", (".xlsx", ".xls", ".csv"), False, False, True, False, "Uses LibreOffice Headless when installed; otherwise renders tabular sheets via ReportLab.", ("pdf-tables-to-excel", "spreadsheet-studio")),
    ToolDefinition("pdf-tables-to-excel", "pdf", "PDF Tables to Excel", "Detect structured tables inside PDFs and export to XLSX.", (".pdf",), False, False, True, False, "Works best on digital text-based PDFs with clear grid or column alignment.", ("excel-to-pdf", "pdf-ocr")),
    ToolDefinition("jpg-to-pdf", "pdf", "JPG to PDF", "Convert one or more JPG images into a multi-page PDF.", (".jpg", ".jpeg"), True, False, True, False, None, ("png-to-pdf", "pdf-to-jpg")),
    ToolDefinition("png-to-pdf", "pdf", "PNG to PDF", "Convert one or more PNG images into a multi-page PDF.", (".png",), True, False, True, False, None, ("jpg-to-pdf", "pdf-to-png")),
    ToolDefinition("pdf-to-jpg", "pdf", "PDF to JPG", "Render each PDF page as a high-resolution JPG image.", (".pdf",), False, False, True, False, None, ("pdf-to-png", "jpg-to-pdf")),
    ToolDefinition("pdf-to-png", "pdf", "PDF to PNG", "Render each PDF page as a lossless PNG image.", (".pdf",), False, False, True, False, None, ("pdf-to-jpg", "png-to-pdf")),
    ToolDefinition("html-to-pdf", "pdf", "HTML to PDF", "Convert sanitized HTML markup or HTML files into PDF.", (".html", ".htm"), False, False, True, False, "Advanced CSS Grid/Flexbox may render simplistically under xhtml2pdf.", ("markdown-studio", "text-to-pdf")),
    ToolDefinition("text-to-pdf", "pdf", "Text to PDF", "Convert plain text files or pasted text into a clean paginated PDF.", (".txt",), False, False, True, False, None, ("pdf-to-text", "markdown-studio")),
    ToolDefinition("pdf-to-text", "pdf", "PDF to Text", "Extract clean UTF-8 text from PDF documents.", (".pdf",), False, False, True, False, None, ("pdf-ocr", "text-to-pdf")),

    # --- PDF Optimization ---
    ToolDefinition("pdf-compress", "pdf", "Compress PDF", "Reduce PDF size with preset compression levels, image downsampling, and scanned optimization.", (".pdf",), False, False, True, False, None, ("pdf-repair", "pdf-merge")),
    ToolDefinition("pdf-repair", "pdf", "Repair PDF", "Recover and rebuild cross-reference tables in damaged PDFs.", (".pdf",), False, False, True, False, "Severely truncated files missing core object streams cannot be recovered.", ("pdf-compress", "pdf-viewer")),

    # --- PDF Security ---
    ToolDefinition("pdf-protect", "pdf", "Password Protect PDF", "Encrypt a PDF with AES-256 user/owner password protection.", (".pdf",), False, False, True, False, None, ("pdf-unlock", "pdf-watermark")),
    ToolDefinition("pdf-unlock", "pdf", "Unlock PDF", "Remove encryption from a PDF using its valid authorized password.", (".pdf",), False, False, True, False, "Requires the valid document password; encryption is never bypassed.", ("pdf-protect", "pdf-metadata")),
    ToolDefinition("pdf-watermark", "pdf", "Add PDF Watermark", "Stamp text or logo watermarks across PDF pages.", (".pdf",), False, False, True, False, None, ("pdf-page-numbers", "pdf-protect")),
    ToolDefinition("pdf-page-numbers", "pdf", "Add Page Numbers", "Insert customizable page numbering headers or footers.", (".pdf",), False, False, True, False, None, ("pdf-watermark", "pdf-merge")),
    ToolDefinition("pdf-redact", "pdf", "Redact PDF", "Permanently scrub matching text patterns or bounding areas from PDFs.", (".pdf",), False, False, True, False, None, ("pdf-protect", "pdf-annotate")),
    ToolDefinition("pdf-sign", "pdf", "Sign PDF", "Place an electronic signature image or typed signature onto PDF pages.", (".pdf",), False, False, True, False, None, ("signature-bg-remover", "pdf-protect")),
    ToolDefinition("pdf-metadata", "pdf", "Edit PDF Metadata", "Inspect and edit PDF title, author, subject, and keywords.", (".pdf",), False, False, True, False, None, ("pdf-protect", "pdf-viewer")),

    # --- Advanced PDF ---
    ToolDefinition("pdf-viewer", "pdf", "PDF Viewer", "Interactive browser PDF viewer with zoom, search, and page navigation.", (".pdf",), False, True, True, False, None, ("pdf-annotate", "pdf-search")),
    ToolDefinition("pdf-annotate", "pdf", "Annotate PDF", "Highlight, underline, and add text, shapes, or images onto PDF pages.", (".pdf",), False, False, True, False, None, ("pdf-redact", "pdf-sign")),
    ToolDefinition("pdf-ocr", "pdf", "OCR Scanned PDF", "Recognize text in scanned PDFs and generate searchable PDF or text output.", (".pdf",), False, False, True, False, "Uses Tesseract OCR when installed; falls back to RapidOCR ONNX locally.", ("pdf-to-text", "image-ocr")),
    ToolDefinition("pdf-search", "pdf", "Search PDF Content", "Search keywords or regex across PDF pages with contextual snippets.", (".pdf",), False, False, True, False, None, ("pdf-viewer", "pdf-to-text")),
    ToolDefinition("pdf-compare", "pdf", "Compare Two PDFs", "Highlight textual and visual page differences between two PDF files.", (".pdf",), True, False, True, False, None, ("doc-compare", "pdf-viewer")),
    ToolDefinition("pdf-extract-images", "pdf", "Extract PDF Images", "Extract all embedded raster images from a PDF as a ZIP bundle.", (".pdf",), False, False, True, False, None, ("pdf-to-png", "image-compress")),

    # --- Image Conversion ---
    ToolDefinition("image-convert", "image", "Image Converter", "Convert JPG, PNG, WebP, HEIC, SVG, BMP, TIFF, and ICO (batch supported).", (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".svg", ".bmp", ".tif", ".tiff", ".ico"), True, False, True, False, None, ("image-compress", "image-resize")),
    ToolDefinition("heic-to-jpg", "image", "HEIC to JPG", "Convert Apple HEIC/HEIF photos into universal JPG images.", (".heic", ".heif"), True, False, True, False, None, ("image-convert", "image-compress")),
    ToolDefinition("svg-to-png", "image", "SVG to PNG", "Rasterize vector SVG graphics to crisp PNG bitmaps.", (".svg",), True, False, True, False, "Complex external CSS filters inside SVG may render simplistically.", ("image-convert", "ico-generator")),
    ToolDefinition("ico-generator", "image", "ICO Favicon Generator", "Generate multi-resolution .ico icon files from images.", (".png", ".jpg", ".jpeg", ".webp", ".svg"), False, False, True, False, None, ("image-resize", "svg-to-png")),

    # --- Image Editing ---
    ToolDefinition("image-crop", "image", "Crop Image", "Crop images to exact coordinates or aspect ratios.", (".jpg", ".jpeg", ".png", ".webp", ".bmp"), False, False, True, False, None, ("image-resize", "passport-photo")),
    ToolDefinition("image-resize", "image", "Resize Image", "Resize images by pixel dimensions or percentage.", (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"), True, False, True, False, None, ("image-crop", "image-compress")),
    ToolDefinition("image-rotate-flip", "image", "Rotate & Flip Image", "Rotate by custom angles or flip horizontally/vertically.", (".jpg", ".jpeg", ".png", ".webp", ".bmp"), True, False, True, False, None, ("image-crop", "image-adjust")),
    ToolDefinition("image-adjust", "image", "Image Adjustments & Filters", "Tune brightness, contrast, saturation, blur, sharpen, grayscale, and filters.", (".jpg", ".jpeg", ".png", ".webp", ".bmp"), False, False, True, False, None, ("image-watermark", "image-enhance")),
    ToolDefinition("image-watermark", "image", "Image Text & Watermark", "Add custom styled text overlays or watermarks onto images.", (".jpg", ".jpeg", ".png", ".webp"), False, False, True, False, None, ("image-rounded", "pdf-watermark")),
    ToolDefinition("image-rounded", "image", "Rounded Corners", "Apply smooth rounded corners with transparent PNG output.", (".jpg", ".jpeg", ".png", ".webp"), False, False, True, False, None, ("image-watermark", "image-bg-remove")),
    ToolDefinition("image-bg-remove", "image", "AI Background Remover", "Remove image backgrounds locally with an AI segmentation model or replace background color.", (".jpg", ".jpeg", ".png", ".webp"), False, False, True, False, "First run downloads the open-source U2Net segmentation weights if not cached.", ("signature-bg-remover", "passport-photo")),

    # --- Image Optimization & Advanced ---
    ToolDefinition("image-compress", "image", "Compress Image", "Optimize image quality, batch compress, or hit a target KB file size with before/after slider.", (".jpg", ".jpeg", ".png", ".webp"), True, False, True, False, None, ("image-exif", "image-convert")),
    ToolDefinition("image-exif", "image", "Image Metadata & Strip EXIF", "Inspect EXIF camera tags and permanently strip metadata for privacy.", (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"), True, False, True, False, None, ("image-compress", "file-inspector")),
    ToolDefinition("passport-photo", "image", "Passport Photo Maker", "Create compliant passport/ID crops and printable multi-photo sheets.", (".jpg", ".jpeg", ".png", ".webp"), False, False, True, False, None, ("image-bg-remove", "image-crop")),
    ToolDefinition("qr-generator", "image", "QR Code Generator", "Create customizable PNG/SVG QR codes for URLs, Wi-Fi, or text.", (), False, False, True, False, None, ("qr-scanner", "barcode-generator")),
    ToolDefinition("qr-scanner", "image", "QR Code Scanner", "Decode QR codes directly from uploaded images.", (".jpg", ".jpeg", ".png", ".webp", ".bmp"), False, False, True, False, None, ("qr-generator", "image-ocr")),
    ToolDefinition("barcode-generator", "image", "Barcode Generator", "Generate Code128, EAN-13, EAN-8, and UPC-A barcodes.", (), False, False, True, False, None, ("qr-generator",)),
    ToolDefinition("image-ocr", "image", "Image to Text (OCR)", "Extract editable text from screenshots, scans, and photos.", (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"), False, False, True, False, "Uses Tesseract OCR when installed; falls back to RapidOCR ONNX locally.", ("pdf-ocr", "qr-scanner")),
    ToolDefinition("color-palette", "image", "Color Palette Extractor", "Extract dominant HEX/RGB color swatches from any image.", (".jpg", ".jpeg", ".png", ".webp"), False, False, True, False, None, ("image-adjust",)),
    ToolDefinition("image-collage", "image", "Image Collage Maker", "Combine multiple photos into customizable grid collages.", (".jpg", ".jpeg", ".png", ".webp"), True, False, True, False, None, ("image-resize", "image-rounded")),
    ToolDefinition("signature-bg-remover", "image", "Signature Background Remover", "Extract crisp transparent handwritten signatures from paper photos.", (".jpg", ".jpeg", ".png", ".webp"), False, False, True, False, None, ("pdf-sign", "image-bg-remove")),
    ToolDefinition("image-enhance", "image", "Image Resolution Enhancer", "Upscale and sharpen low-resolution images using OpenCV Lanczos + CLAHE.", (".jpg", ".jpeg", ".png", ".webp"), False, False, True, False, "Uses classical OpenCV Lanczos upscaling and local contrast sharpening rather than generative AI hallucination.", ("image-adjust", "image-resize")),

    # --- Document Tools ---
    ToolDefinition("docx-viewer", "document", "DOCX Viewer & Editor", "View and edit Word documents with formatting and export to DOCX.", (".docx",), False, False, True, False, None, ("word-to-txt", "word-to-pdf")),
    ToolDefinition("word-to-txt", "document", "Word to TXT", "Extract clean plain text from DOCX files.", (".docx",), False, False, True, False, None, ("txt-to-word", "docx-viewer")),
    ToolDefinition("txt-to-word", "document", "TXT to Word", "Convert plain text into a formatted DOCX document.", (".txt",), False, False, True, False, None, ("word-to-txt", "word-to-pdf")),
    ToolDefinition("markdown-studio", "document", "Markdown Studio", "Live split Markdown editor with export to sanitized HTML or PDF.", (".md", ".markdown", ".txt"), False, True, True, False, None, ("html-to-pdf", "text-utilities")),
    ToolDefinition("doc-compare", "document", "Document Comparison", "Compare two text or DOCX documents side-by-side with line diffs.", (".docx", ".txt", ".md"), True, False, True, False, None, ("pdf-compare", "text-utilities")),
    ToolDefinition("text-utilities", "document", "Text Utilities Suite", "Word/char counter, duplicate remover, case converter, find & replace, and formatter.", (".txt", ".md"), False, True, True, False, None, ("markdown-studio", "doc-compare")),
    ToolDefinition("docx-metadata", "document", "Document Metadata Viewer", "Inspect and edit DOCX author, title, revision, and properties.", (".docx",), False, False, True, False, None, ("pdf-metadata", "docx-viewer")),
    ToolDefinition("resume-builder", "document", "Resume Builder", "Build a structured professional resume exported to PDF and DOCX.", (), False, False, True, False, None, ("letter-generator", "ai-assistant")),
    ToolDefinition("invoice-generator", "document", "Invoice Generator", "Generate itemized branded invoices in PDF and DOCX formats.", (), False, False, True, False, None, ("certificate-generator", "expense-tracker")),
    ToolDefinition("letter-generator", "document", "Letter Generator", "Draft formal business or cover letters exported to PDF and DOCX.", (), False, False, True, False, None, ("resume-builder", "ai-assistant")),
    ToolDefinition("certificate-generator", "document", "Certificate Generator", "Design downloadable achievement certificates in PDF format.", (), False, False, True, False, None, ("invoice-generator", "pdf-sign")),

    # --- Excel & Data Tools ---
    ToolDefinition("spreadsheet-studio", "spreadsheet", "Excel & CSV Studio", "View, clean duplicates/missing data, sort, filter, analyze stats, chart, and convert XLSX/CSV/JSON.", (".xlsx", ".xls", ".csv", ".json"), False, False, True, False, None, ("excel-merge", "excel-split")),
    ToolDefinition("excel-merge", "spreadsheet", "Merge Excel Files", "Combine multiple XLSX/CSV files into one multi-sheet or appended workbook.", (".xlsx", ".csv"), True, False, True, False, None, ("excel-split", "spreadsheet-studio")),
    ToolDefinition("excel-split", "spreadsheet", "Split Excel Sheets", "Export every worksheet of an XLSX workbook as separate files in a ZIP.", (".xlsx",), False, False, True, False, None, ("excel-merge", "spreadsheet-studio")),

    # --- File Management Tools ---
    ToolDefinition("zip-create", "files", "ZIP Creator", "Bundle multiple uploaded files into a compressed ZIP archive.", (), True, False, True, False, None, ("zip-extract", "bulk-rename")),
    ToolDefinition("zip-extract", "files", "ZIP Extractor", "Safely inspect and extract ZIP archives with ZIP-bomb & traversal guards.", (".zip",), False, False, True, False, None, ("zip-create", "file-inspector")),
    ToolDefinition("file-inspector", "files", "File Inspector & Checksums", "Detect true magic-byte file type, view metadata, calculate size, and generate MD5/SHA hashes.", (), True, False, True, False, None, ("duplicate-detector", "temp-share")),
    ToolDefinition("bulk-rename", "files", "Bulk File Renamer", "Apply prefixes, suffixes, regex replacements, and sequential numbering.", (), True, False, True, False, None, ("zip-create", "file-inspector")),
    ToolDefinition("duplicate-detector", "files", "Duplicate File Detector", "Find identical files across a batch using SHA-256 content fingerprints.", (), True, False, True, False, None, ("file-inspector", "zip-create")),
    ToolDefinition("text-merge", "files", "Text File Merger", "Concatenate multiple TXT, CSV, or log files with optional headers/separators.", (".txt", ".md", ".csv", ".log"), True, False, True, False, None, ("text-utilities", "zip-create")),
    ToolDefinition("temp-share", "files", "Temporary File Share", "Create expiring, download-capped, optional-password share links.", (), False, False, True, False, None, ("zip-create", "file-inspector")),

    # --- Audio & Video Tools ---
    ToolDefinition("media-extract-audio", "media", "Extract Audio / MP4 to MP3", "Extract audio tracks from video files into MP3, WAV, AAC, or FLAC.", (".mp4", ".mov", ".mkv", ".avi", ".webm"), False, False, True, False, None, ("media-remove-audio", "media-audio-convert")),
    ToolDefinition("media-compress", "media", "Audio & Video Compressor", "Reduce video or audio bitrate/file size using FFmpeg.", (".mp4", ".mov", ".mkv", ".avi", ".webm", ".mp3", ".wav", ".aac", ".ogg", ".flac"), False, False, True, False, None, ("media-resolution", "media-trim")),
    ToolDefinition("media-trim", "media", "Audio & Video Trimmer", "Cut exact start-to-end segments from audio or video media.", (".mp4", ".mov", ".mkv", ".webm", ".mp3", ".wav", ".ogg", ".flac"), False, False, True, False, None, ("media-compress", "media-gif")),
    ToolDefinition("media-gif", "media", "Video ↔ GIF Converter", "Convert video clips to optimized animated GIFs or GIFs back to MP4.", (".mp4", ".mov", ".webm", ".gif"), False, False, True, False, None, ("media-trim", "media-thumbnail")),
    ToolDefinition("media-audio-convert", "media", "Audio Format Converter", "Convert between MP3, WAV, AAC, OGG, and FLAC formats.", (".mp3", ".wav", ".aac", ".ogg", ".flac", ".m4a"), False, False, True, False, None, ("media-extract-audio", "media-compress")),
    ToolDefinition("media-thumbnail", "media", "Video Thumbnail Generator", "Capture sharp frame thumbnails at any timestamp from a video.", (".mp4", ".mov", ".mkv", ".avi", ".webm"), False, False, True, False, None, ("media-gif", "media-extract-audio")),
    ToolDefinition("media-remove-audio", "media", "Remove Audio from Video", "Strip audio tracks cleanly without re-encoding video frames.", (".mp4", ".mov", ".mkv", ".avi", ".webm"), False, False, True, False, None, ("media-extract-audio", "media-resolution")),
    ToolDefinition("media-resolution", "media", "Adjust Video Resolution", "Scale video to 1080p, 720p, 480p, 360p, or custom dimensions.", (".mp4", ".mov", ".mkv", ".avi", ".webm"), False, False, True, False, None, ("media-compress", "media-trim")),

    # --- Productivity Workspace ---
    ToolDefinition("todo-planner", "productivity", "Tasks, Planner & Calendar", "Manage to-do lists, daily time-blocks, and calendar schedules.", (), False, False, False, False, None, ("notes-workspace", "pomodoro")),
    ToolDefinition("notes-workspace", "productivity", "Notes & Sticky Board", "Rich notes and color-coded sticky notes persisted to your workspace.", (), False, False, False, False, None, ("todo-planner", "markdown-studio")),
    ToolDefinition("expense-tracker", "productivity", "Expense Tracker", "Log expenses with category breakdowns and visual charts.", (), False, False, False, False, None, ("invoice-generator", "todo-planner")),
    ToolDefinition("pomodoro", "productivity", "Pomodoro Timer", "Configurable focus and break timer running directly in browser.", (), False, True, True, False, None, ("todo-planner", "calculators")),
    ToolDefinition("calculators", "productivity", "Calculators & Unit Converter", "Scientific, EMI, Percentage, Age, Date Difference, and Unit conversions.", (), False, True, True, False, None, ("dev-utilities", "expense-tracker")),
    ToolDefinition("dev-utilities", "productivity", "Dev & Encoding Utilities", "Cryptographic Password & UUID generators, JSON formatter, URL & Base64 codecs, Clipboard pad.", (), False, True, True, False, None, ("calculators", "file-inspector")),

    # --- AI Assistant ---
    ToolDefinition("ai-assistant", "ai", "AI Office Assistant & RAG", "Summarize, chat across documents with hybrid vector RAG & page citations, OCR scans, rewrite, translate, and analyze spreadsheets.", (".pdf", ".docx", ".pptx", ".txt", ".md", ".csv", ".xlsx", ".png", ".jpg", ".jpeg", ".webp"), False, False, False, False, "Requires explicit user consent and configured server LLM API key.", ("pdf-ocr", "spreadsheet-studio")),
)

TOOL_BY_SLUG: dict[str, ToolDefinition] = {t.slug: t for t in TOOL_CATALOG}

EXTENSION_RECOMMENDATIONS: dict[str, list[str]] = {
    ".pdf": ["pdf-compress", "pdf-to-word", "pdf-merge", "pdf-ocr", "ai-assistant"],
    ".docx": ["word-to-pdf", "docx-viewer", "word-to-txt", "doc-compare"],
    ".xlsx": ["spreadsheet-studio", "excel-to-pdf", "excel-split", "excel-merge"],
    ".csv": ["spreadsheet-studio", "excel-to-pdf", "excel-merge"],
    ".json": ["spreadsheet-studio", "dev-utilities"],
    ".jpg": ["image-compress", "image-bg-remove", "image-convert", "jpg-to-pdf", "image-ocr"],
    ".jpeg": ["image-compress", "image-bg-remove", "image-convert", "jpg-to-pdf"],
    ".png": ["image-compress", "image-bg-remove", "png-to-pdf", "ico-generator"],
    ".heic": ["heic-to-jpg", "image-convert"],
    ".svg": ["svg-to-png", "ico-generator"],
    ".zip": ["zip-extract", "file-inspector"],
    ".mp4": ["media-extract-audio", "media-compress", "media-gif", "media-trim"],
    ".mp3": ["media-audio-convert", "media-trim", "media-compress"],
    ".md": ["markdown-studio", "text-utilities"],
    ".txt": ["text-to-pdf", "txt-to-word", "text-utilities"],
}


def get_catalog_dicts(configs: dict[str, ToolConfig] | None = None) -> list[dict]:
    """Merge declarative tool metadata with DB admin overrides."""
    items: list[dict] = []
    for tool in TOOL_CATALOG:
        data = asdict(tool)
        data["accepted_extensions"] = list(tool.accepted_extensions)
        data["related_slugs"] = list(tool.related_slugs)
        cfg = configs.get(tool.slug) if configs else None
        data["is_enabled"] = cfg.is_enabled if cfg else True
        data["max_file_size_mb"] = cfg.max_file_size_mb if cfg else 100
        if cfg:
            data["guest_allowed"] = cfg.guest_allowed
            data["experimental"] = cfg.experimental
            if cfg.limitation_note:
                data["limitation_note"] = cfg.limitation_note
        items.append(data)
    return items


async def seed_tool_configs(db: AsyncSession) -> None:
    """Ensure every catalog tool has a corresponding ToolConfig row."""
    existing = {row.tool_slug for row in (await db.execute(select(ToolConfig))).scalars().all()}
    for tool in TOOL_CATALOG:
        if tool.slug not in existing:
            db.add(
                ToolConfig(
                    tool_slug=tool.slug,
                    category=tool.category,
                    display_name=tool.name,
                    is_enabled=True,
                    max_file_size_mb=100,
                    guest_allowed=tool.guest_allowed,
                    experimental=tool.experimental,
                    limitation_note=tool.limitation_note,
                )
            )
    await db.commit()
