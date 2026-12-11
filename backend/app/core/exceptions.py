"""Domain exceptions and centralized FastAPI error handlers."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import get_logger

logger = get_logger("officehub.exceptions")


class OfficeHubError(Exception):
    """Base application exception mapped to structured JSON API responses."""

    status_code: int = 400
    code: str = "BAD_REQUEST"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.details = details or {}


class AuthenticationError(OfficeHubError):
    status_code = 401
    code = "AUTHENTICATION_FAILED"


class AuthorizationError(OfficeHubError):
    status_code = 403
    code = "FORBIDDEN"


class NotFoundError(OfficeHubError):
    status_code = 404
    code = "NOT_FOUND"


class ConflictError(OfficeHubError):
    status_code = 409
    code = "CONFLICT"


class ValidationError(OfficeHubError):
    status_code = 422
    code = "VALIDATION_ERROR"


class UnsupportedFormatError(OfficeHubError):
    status_code = 415
    code = "UNSUPPORTED_MEDIA_TYPE"


class FileTooLargeError(OfficeHubError):
    status_code = 413
    code = "FILE_TOO_LARGE"


class EncryptedDocumentError(OfficeHubError):
    status_code = 422
    code = "ENCRYPTED_DOCUMENT"


class CorruptedFileError(OfficeHubError):
    status_code = 422
    code = "CORRUPTED_FILE"


class ProcessingTimeoutError(OfficeHubError):
    status_code = 504
    code = "PROCESSING_TIMEOUT"


class ExternalProviderConsentError(OfficeHubError):
    status_code = 403
    code = "AI_CONSENT_REQUIRED"


def _error_body(code: str, message: str, details: dict[str, object] | None = None) -> dict[str, object]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Attach unified error handlers for OfficeHub, validation, HTTP, and unexpected errors."""

    @app.exception_handler(OfficeHubError)
    async def handle_officehub_error(_: Request, exc: OfficeHubError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {
                "field": ".".join(str(part) for part in err.get("loc", [])),
                "message": err.get("msg", "Invalid input"),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=_error_body("VALIDATION_ERROR", "Request validation failed.", {"fields": errors}),
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body("HTTP_ERROR", str(exc.detail)),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled server exception",
            extra={"extra_data": {"path": request.url.path, "method": request.method}},
        )
        return JSONResponse(
            status_code=500,
            content=_error_body(
                "INTERNAL_SERVER_ERROR",
                "An unexpected internal error occurred while processing your request.",
            ),
        )
