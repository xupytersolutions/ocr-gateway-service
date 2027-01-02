from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from uuid import UUID

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from app.config.constants import MAX_METHOD_LENGTH, MAX_PATH_LENGTH, MAX_REQUEST_ID_LENGTH
from app.core.app_logging import get_logger
from app.db.models.request_log import ApiRequestLog
from app.db.session import SessionLocal

logger = get_logger("app.request_capture")

SKIP_PATHS = frozenset({"/", "/health", "/ready", "/docs", "/redoc", "/openapi.json"})


def _application_uuid(request: Request) -> UUID | None:
    value = getattr(request.state, "application_id", None)
    if not isinstance(value, str):
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


def _request_id(request: Request) -> str | None:
    value = getattr(request.state, "request_id", None)
    if not isinstance(value, str) or not value:
        return None
    return value[:MAX_REQUEST_ID_LENGTH]


async def record_request(request: Request, status_code: int, latency_ms: float) -> None:
    try:
        async with SessionLocal() as session:
            session.add(
                ApiRequestLog(
                    application_id=_application_uuid(request),
                    method=request.method[:MAX_METHOD_LENGTH],
                    path=request.url.path[:MAX_PATH_LENGTH],
                    status_code=status_code,
                    latency_ms=latency_ms,
                    request_id=_request_id(request),
                )
            )
            await session.commit()
    except Exception:
        logger.exception("failed to capture api request log")


class RequestCaptureMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.url.path in SKIP_PATHS:
            return await call_next(request)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            await record_request(request, 500, latency_ms)
            raise
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        await record_request(request, int(response.status_code), latency_ms)
        return response
