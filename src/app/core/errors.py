from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import get_logger

logger = get_logger("app.errors")


@dataclass(frozen=True)
class AppError(Exception):
    code: str
    message: str
    status_code: int = 400
    details: list[dict[str, Any]] | None = None


class NotFoundError(AppError):
    def __init__(self, message: str = "Resource not found"):
        super().__init__(code="RESOURCE_NOT_FOUND", message=message, status_code=404)


class ConflictError(AppError):
    def __init__(
        self, code: str = "CONFLICT", message: str = "Request conflicts with current state"
    ):
        super().__init__(code=code, message=message, status_code=409)


def error_payload(
    code: str,
    message: str,
    *,
    status: str,
    errors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "data": {"errors": errors or [{"code": code, "message": message}]},
        "status": status,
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
) -> JSONResponse:
    response = JSONResponse(
        status_code=status_code,
        content=error_payload(code, message, status=status, errors=errors),
    )
    request_id = getattr(request.state, "request_id", None)
    correlation_id = getattr(request.state, "correlation_id", None)
    if request_id:
        response.headers["X-Request-Id"] = str(request_id)
    if correlation_id:
        response.headers["X-Correlation-Id"] = str(correlation_id)
    return response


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
        status = exc.code.lower()
        return _json_error(
            request,
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            status=status,
            errors=exc.details,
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
