from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.app_logging import get_logger
from app.core.errors import (
    HTTP_STATUS_ERROR_CODES,
    HTTP_STATUS_MESSAGES,
    HTTP_STATUS_STATUSES,
    AppError,
    error_content,
)

logger = get_logger("app.errors")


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


async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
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


def register_exception_handlers(app: FastAPI) -> None:
    app.exception_handler(AppError)(handle_app_error)
    app.exception_handler(RequestValidationError)(handle_validation_error)
    app.exception_handler(StarletteHTTPException)(handle_http_error)
    app.exception_handler(Exception)(handle_unexpected)
