# OfficeHub REST & WebSocket API Reference

Base URL: `/api/v1`

| Group | Prefix | Key Endpoints |
|---|---|---|
| **System** | `/system` | `GET /health`, `GET /capabilities`, `GET /tools`, `GET /recommend?filename=...` |
| **Auth** | `/auth` | `POST /register`, `POST /login`, `POST /refresh`, `POST /logout`, `POST /guest`, `GET /me`, `POST /verify-email`, `POST /forgot-password`, `POST /reset-password`, `POST /change-password`, `GET /sessions`, `DELETE /sessions/{id}`, `DELETE /account`, `GET /google/login`, `GET /google/callback` |
| **Users** | `/users` | `PATCH /profile`, `PATCH /preferences`, `GET /favorites`, `POST /favorites/toggle`, `GET /history`, `GET /dashboard-summary` |
| **Jobs & Files** | `/jobs` | `POST /upload`, `GET /`, `GET /{job_id}`, `POST /{job_id}/cancel`, `GET /files/{file_id}/download`, `GET /{job_id}/download-zip`, `WS /ws/{job_id}` |
| **PDF Tools** | `/pdf` | `GET /inspect/{file_id}`, `GET /thumbnail/{file_id}/{page_num}`, `POST /run/{tool_slug}` |
| **Image Tools** | `/image` | `POST /run/{tool_slug}` |
| **Document Tools** | `/document` | `POST /run/{tool_slug}` |
| **Spreadsheet Tools** | `/spreadsheet` | `GET /inspect/{file_id}`, `POST /run/{tool_slug}` |
| **File Management** | `/files` | `POST /share`, `GET /share/{token}`, `POST /share/{token}/download`, `POST /run/{tool_slug}` |
| **Audio & Video** | `/media` | `POST /run/{tool_slug}` |
| **Productivity** | `/productivity` | `GET/POST/PATCH/DELETE /notes`, `GET/POST/PATCH/DELETE /tasks`, `GET/POST/DELETE /expenses`, `POST /feedback` |
| **Workflows** | `/workflows` | `GET/POST/PATCH/DELETE /`, `POST /execute`, `POST /{workflow_id}/run` |
| **AI Assistant** | `/ai` | `GET /status`, `POST /consent`, `POST /index-document`, `POST /rag/chat`, `POST /assist`, `GET /conversations` |
| **Admin** | `/admin` | `GET /overview`, `GET/PATCH /users`, `GET/PATCH /tools`, `GET /failed-jobs`, `GET /logs`, `GET/PATCH /feedback` |

Interactive OpenAPI Swagger documentation is served automatically at `/docs`.
