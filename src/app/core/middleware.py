import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from app.core.logging import (
    correlation_id_ctx,
    get_logger,
    request_id_ctx,
    tenant_id_ctx,
    user_id_ctx,
)

logger = get_logger("app.http")


def _resolve_request_id(request: Request) -> str:
    return request.headers.get("x-request-id") or uuid.uuid4().hex


def _resolve_correlation_id(request: Request) -> str:
    return request.headers.get("x-correlation-id") or uuid.uuid4().hex


def _resolve_identity(request: Request) -> tuple[str | None, str | None]:
    # Starters have no auth; populate when upstream/auth middleware sets these.
    user = getattr(getattr(request, "state", None), "user_id", None)
    tenant = getattr(getattr(request, "state", None), "tenant_id", None)
    user_header = request.headers.get("x-user-id")
    tenant_header = request.headers.get("x-tenant-id")
    return (str(user) if user else user_header), (str(tenant) if tenant else tenant_header)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = _resolve_request_id(request)
        correlation_id = _resolve_correlation_id(request)
        user_id, tenant_id = _resolve_identity(request)
        request_id_token = request_id_ctx.set(request_id)
        correlation_id_token = correlation_id_ctx.set(correlation_id)
        user_id_token = user_id_ctx.set(user_id)
        tenant_id_token = tenant_id_ctx.set(tenant_id)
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
            response.headers["X-Request-Id"] = request_id
            response.headers["X-Correlation-Id"] = correlation_id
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
