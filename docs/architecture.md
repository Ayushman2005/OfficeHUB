# OfficeHub Architecture & Security Guide

## 1. High-Level Architecture

OfficeHub is structured as a decoupled monorepo:
- **Frontend (`frontend/`)**: React 19 + TypeScript + Vite + Tailwind CSS + Framer Motion + Recharts + Zustand + TanStack Query. All tool routes are code-split via `React.lazy`, with lightweight utilities (Pomodoro, Scientific/EMI/Percentage/Age/Date/Unit calculators, Password/UUID/JSON/URL/Base64 tools, browser PDF viewing) executed locally in the browser.
- **Backend (`backend/`)**: Async FastAPI REST & WebSocket service backed by SQLAlchemy 2.x, Alembic migrations, Argon2id (`pwdlib`), PyJWT access/refresh cookies, SlowAPI rate limiting, and pure processing engines (`app/engines/`).
- **Workers & Dual-Mode Infrastructure**:
  - **Production / Docker**: PostgreSQL + Redis + Celery Workers + Celery Beat + LibreOffice Headless + Tesseract OCR + FFmpeg.
  - **Local Windows / Dev**: SQLite (`aiosqlite`) + in-process async worker pool + `imageio-ffmpeg` + `rapidocr-onnxruntime` + Python `ReportLab` Office fallbacks.

## 2. Security & Privacy Controls

1. **Upload Validation**: Every upload runs through `validate_uploaded_bytes()` (`app/utils/file_security.py`) enforcing configurable size limits, executable header blocking (`MZ`, `ELF`, `Mach-O`), magic-byte verification (`filetype` + `puremagic`), sanitized filenames, and optional ClamAV `INSTREAM` scanning.
2. **ZIP Bomb & Path Traversal Protection**: `safe_join()` guarantees all storage reads/writes stay inside `storage_root`. `validate_zip_archive()` inspects ZIP central directories prior to extraction to block zip-slip (`..`), symlinks, excessive entry counts, uncompressed size caps, and high compression ratios.
3. **Authentication & Session Isolation**: Passwords use Argon2id; refresh tokens are SHA-256 hashed in `user_sessions` and rotated on refresh; browser auth uses HTTP-only cookies. Every file & job enforces strict owner (`user_id` or `guest_session_id`) verification.
4. **Automatic 60-Minute File Retention**: Temporary uploads and processed outputs carry `expires_at = created_at + FILE_RETENTION_MINUTES` (default `60`). A background reaper task removes expired files and marks expired jobs.
5. **Privacy-Safe Logging & Admin Isolation**: `StructuredJsonFormatter` redacts tokens, passwords, and document fields. Admin endpoints (`/api/v1/admin/*`) return only aggregate telemetry, user status toggles, tool settings, feedback, and non-sensitive audit logs—never private user documents or workspace notes/tasks/expenses.
6. **Optional AI Consent Gate**: External AI calls require server-side API keys (never sent to the browser) AND explicit user consent (`ai_consent_granted`).
