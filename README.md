# OfficeHub — All-in-One Productivity Suite

OfficeHub is a full-stack productivity suite unifying PDF processing, image editing, document generation, spreadsheet analytics, file utilities, FFmpeg audio/video conversion, personal workspace tools, reusable multi-step workflows, and optional RAG-powered AI assistance.

## Key Capabilities

- **PDF Suite**: Merge, split, extract, delete, drag-and-drop reorder, rotate, duplicate, crop, compress, repair, AES-256 protect/unlock, watermark, page numbers, permanent redaction, electronic signature pad, metadata editor, browser viewer (`pdfjs-dist`), annotate, OCR, search, compare, extract embedded images, and conversions (Word, PowerPoint, Excel, JPG/PNG, HTML, Text).
- **Image Studio**: Format conversion (JPG, PNG, WebP, HEIC, SVG, BMP, TIFF, multi-size ICO), crop, resize, rotate/flip, adjustments & filters, watermarks, rounded corners, local AI background removal (`rembg`), target-KB compression with before/after slider, EXIF viewer/stripper, passport photo maker, QR generator & scanner, barcode generator, OCR, color palette extractor, collage maker, signature background remover, and OpenCV resolution enhancer.
- **Document & Data**: DOCX viewer & rich Word editor, live Markdown studio, document diff, text utilities, Resume/Invoice/Letter/Certificate builders, Excel/CSV/JSON studio (cleaning, stats, Recharts visualizations, merge, split).
- **Files & Media**: Safe ZIP creator/extractor (with zip-slip & ZIP-bomb protection), magic-byte inspector, checksums, bulk rename, duplicate detector, temporary expiring password-protected shares, and real FFmpeg audio/video processing.
- **Personal Workspace & Workflows**: Persistent tasks/daily planner/calendar, notes & sticky board, expense tracker, Pomodoro timer, scientific/EMI/percentage/age/date/unit calculators, cryptographic password & UUID generators, JSON/URL/Base64 utilities, and saved multi-step workflows.
- **Optional AI Assistant**: Consent-gated RAG document Q&A with `[Page X]` source citations and writing tools across Gemini, Groq, and OpenAI-compatible providers.
- **Security & Admin**: Argon2id passwords, HTTP-only JWT cookies, refresh token rotation, rate limiting, 60-minute automatic temporary file cleanup, and a privacy-isolated Admin Console.

---

## Local Quick Start (Windows / macOS / Linux)

### 1. Configure Environment
```bash
cp .env.example .env
```
To enable **Firebase Google Sign-In** (for both login and registration), enable the Google sign-in provider in Firebase Authentication and set `FIREBASE_PROJECT_ID`, `FIREBASE_API_KEY`, `FIREBASE_AUTH_DOMAIN`, and `FIREBASE_APP_ID` in `.env`.

### 2. Start Backend API (`FastAPI`)
```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
*Note: Locally on Windows without PostgreSQL, Redis, LibreOffice, or Tesseract installed, OfficeHub automatically runs in zero-infra mode using SQLite (`officehub.db`), bundled `imageio-ffmpeg`, `rapidocr-onnxruntime`, and Python ReportLab Office fallbacks.*

### 3. Start Frontend (`React + Vite`)
```bash
cd frontend
npm install
npm run dev
```
Or from the repo root on Windows, launch both backend and frontend together:
```powershell
.\start-dev.ps1
```
Open **http://localhost:5173** in your browser.
Default bootstrapped development admin credentials (from `.env.example`): `admin@officehub.dev` / `AdminChangeMe123!` (change immediately in production).

---

## Docker Compose Deployment (Full Production Stack)

Includes PostgreSQL 16, Redis 7, FastAPI Backend, Celery Worker, Celery Beat (60-min TTL cleanup), LibreOffice Headless, Tesseract OCR, FFmpeg, and Nginx Frontend:

```bash
docker compose up --build -d
```
Access OfficeHub at **http://localhost:8080** and API docs at **http://localhost:8000/docs**.

---

## Testing & Verification

### Backend (`Pytest` + `Ruff`)
```bash
cd backend
pytest -v
ruff check app tests
```

### Frontend (`TypeScript` + `Vitest` + `Playwright`)
```bash
cd frontend
npm run lint
npm run test
npm run build
npm run test:e2e
```

---

## Additional Documentation

- [Architecture & Security Guide](docs/architecture.md)
- [Conversion Limitations & Licensing Notes](docs/limitations.md)
- [REST & WebSocket API Reference](docs/api.md)
