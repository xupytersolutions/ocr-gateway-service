import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from app.core.logging import (
    api_key_id_ctx,
    application_id_ctx,
    correlation_id_ctx,
    get_logger,
    request_id_ctx,
    tenant_id_ctx,
    user_id_ctx,
)

logger = get_logger("app.http")

REQUEST_ID_HEADER = "X-Request-ID"
CORRELATION_ID_HEADER = "X-Correlation-ID"
MAX_TRACE_ID_LENGTH = 64


def _header_value(request: Request, name: str) -> str | None:
    value = request.headers.get(name, "").strip()
    if 0 < len(value) <= MAX_TRACE_ID_LENGTH:
        return value
    return None


def _resolve_request_id(request: Request) -> str:
    return _header_value(request, REQUEST_ID_HEADER) or uuid.uuid4().hex


def _resolve_correlation_id(request: Request, request_id: str) -> str:
    return _header_value(request, CORRELATION_ID_HEADER) or request_id


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = _resolve_request_id(request)
        correlation_id = _resolve_correlation_id(request, request_id)
        request_id_token = request_id_ctx.set(request_id)
        correlation_id_token = correlation_id_ctx.set(correlation_id)
        user_id_token = user_id_ctx.set(None)
        tenant_id_token = tenant_id_ctx.set(None)
        application_id_token = application_id_ctx.set(None)
        api_key_id_token = api_key_id_ctx.set(None)
        request.state.request_id = request_id
        request.state.correlation_id = correlation_id

        start = time.perf_counter()
        is_probe = request.url.path in {"/health", "/ready"}
        log = logger.debug if is_probe else logger.info
        log(
            "request received",
            extra={
                "extra_fields": {
                    "event": "http_request_received",
                    "method": request.method,
                    "path": request.url.path,
                    "query": str(request.url.query or ""),
                    "client_ip": request.client.host if request.client else None,
                }
            },
        )
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.exception(
                "request failed",
                extra={
                    "extra_fields": {
                        "event": "http_request_failed",
                        "method": request.method,
                        "path": request.url.path,
                        "duration_ms": duration_ms,
                    }
                },
            )
            raise
        else:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            response.headers[REQUEST_ID_HEADER] = request_id
            response.headers[CORRELATION_ID_HEADER] = correlation_id
            status_code = int(response.status_code)
            log(
                "request completed",
                extra={
                    "extra_fields": {
                        "event": "http_request_completed",
                        "method": request.method,
                        "path": request.url.path,
                        "status_code": status_code,
                        "duration_ms": duration_ms,
                    }
                },
            )
            return response
        finally:
            request_id_ctx.reset(request_id_token)
            correlation_id_ctx.reset(correlation_id_token)
            user_id_ctx.reset(user_id_token)
            tenant_id_ctx.reset(tenant_id_token)
            application_id_ctx.reset(application_id_token)
            api_key_id_ctx.reset(api_key_id_token)
