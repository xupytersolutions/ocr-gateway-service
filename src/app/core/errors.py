from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger

logger = get_logger("app.errors")

HTTP_STATUS_ERROR_CODES: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "RESOURCE_NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "DOCUMENT_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMITED",
    500: "INTERNAL_ERROR",
    502: "PROVIDER_ERROR",
    503: "SERVICE_UNAVAILABLE",
    504: "OCR_TIMEOUT",
}

HTTP_STATUS_MESSAGES: dict[int, str] = {
    400: "Request is invalid",
    401: "Authentication required",
    403: "Forbidden",
    404: "Resource not found",
    405: "Method not allowed",
    409: "Request conflicts with current state",
    413: "Document exceeds size limit",
    415: "Unsupported media type",
    422: "Validation failed",
    429: "Too many requests",
    500: "Internal server error",
    502: "Upstream OCR provider failed",
    503: "Service unavailable",
    504: "OCR processing timed out",
}

HTTP_STATUS_STATUSES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "too_many_requests",
    500: "internal_error",
    502: "bad_gateway",
    503: "service_unavailable",
    504: "gateway_timeout",
}


@dataclass(frozen=True)
class ErrorItem:
    code: str
    message: str
    field: str | None = None


class AppError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details
        self.headers = headers
        super().__init__(message)


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found"):
        super().__init__(code="RESOURCE_NOT_FOUND", message=message, status_code=404)


class ConflictError(AppError):
    def __init__(
        self, code: str = "CONFLICT", message: str = "Request conflicts with current state"
    ):
        super().__init__(code=code, message=message, status_code=409)


def request_meta(request: Request) -> dict[str, object]:
    request_id = getattr(request.state, "request_id", "")
    correlation_id = getattr(request.state, "correlation_id", "")
    return {
        "requestId": request_id if isinstance(request_id, str) else "",
        "correlationId": correlation_id if isinstance(correlation_id, str) else "",
    }


def error_content(
    request: Request,
    code: str,
    message: str,
    status: str,
    errors: list[dict[str, Any]] | list[ErrorItem] | None = None,
) -> dict[str, Any]:
    items = errors or [{"code": code, "message": message, "field": None}]
    return {
        "data": {"errors": jsonable_encoder(items)},
        "status": status,
        "meta": request_meta(request),
    }


def _request_context(request: Request) -> dict[str, Any]:
    return {
        "method": request.method,
        "path": request.url.path,
        "request_id": getattr(request.state, "request_id", None),
        "correlation_id": getattr(request.state, "correlation_id", None),
    }


def _json_error(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    status: str,
    errors: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=error_content(request, code, message, status, errors),
        headers=headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        logger.warning(
            "application error",
            extra={
                "extra_fields": {
                    **_request_context(request),
                    "error_code": exc.code,
                    "status_code": exc.status_code,
                }
            },
        )
        status = HTTP_STATUS_STATUSES.get(exc.status_code, exc.code.lower())
        return _json_error(
            request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            status=status,
            errors=exc.details,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = [
            {
                "code": "VALIDATION_ERROR",
                "message": err.get("msg", "Invalid value"),
                "field": ".".join(str(x) for x in err.get("loc", [])),
            }
            for err in exc.errors()
        ]
        logger.warning(
            "validation error",
            extra={
                "extra_fields": {
                    **_request_context(request),
                    "error_code": "VALIDATION_ERROR",
                    "status_code": 422,
                }
            },
        )
        return _json_error(
            request,
            status_code=422,
            code="VALIDATION_ERROR",
            message="Validation failed",
            status="validation_error",
            errors=errors,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = HTTP_STATUS_ERROR_CODES.get(exc.status_code, "HTTP_ERROR")
        message = HTTP_STATUS_MESSAGES.get(exc.status_code, "Request failed")
        status = HTTP_STATUS_STATUSES.get(exc.status_code, "error")
        headers = exc.headers if isinstance(exc.headers, dict) else None
        return _json_error(
            request,
            status_code=exc.status_code,
            code=code,
            message=message,
            status=status,
            headers=headers,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "unhandled error",
            extra={
                "extra_fields": {
                    **_request_context(request),
                    "error_code": "INTERNAL_ERROR",
                    "status_code": 500,
                }
            },
        )
        return _json_error(
            request,
            status_code=500,
            code="INTERNAL_ERROR",
            message="Internal server error",
            status="internal_error",
        )
