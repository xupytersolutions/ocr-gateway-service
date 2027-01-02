from collections.abc import AsyncIterator

import httpx2

from app.core.app_logging import correlation_id_ctx, request_id_ctx


def _trace_headers() -> dict[str, str]:
    headers: dict[str, str] = {}
    request_id = request_id_ctx.get()
    correlation_id = correlation_id_ctx.get()
    if request_id:
        headers["X-Request-Id"] = request_id
    if correlation_id:
        headers["X-Correlation-Id"] = correlation_id
    return headers


async def get_http_client() -> AsyncIterator[httpx2.AsyncClient]:
    async with httpx2.AsyncClient(timeout=10.0, headers=_trace_headers()) as client:
        yield client
