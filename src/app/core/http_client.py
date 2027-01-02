from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx
import httpx2

from app.core.app_logging import correlation_id_ctx, request_id_ctx


class HttpClientError(Exception):
    pass


class HttpClientTimeoutError(HttpClientError):
    pass


@dataclass(frozen=True)
class HttpResponse:
    status_code: int
    text: str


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


async def fetch_bytes(
    url: str,
    *,
    timeout: float,
    follow_redirects: bool = False,
) -> bytes:
    try:
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=follow_redirects,
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
            return response.content
    except httpx.TimeoutException as exc:
        raise HttpClientTimeoutError(str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HttpClientError(str(exc)) from exc


async def post_bytes(
    url: str,
    *,
    content: bytes,
    headers: dict[str, str],
    timeout: float,
) -> HttpResponse:
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, content=content, headers=headers)
    except httpx.TimeoutException as exc:
        raise HttpClientTimeoutError(str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HttpClientError(str(exc)) from exc
    return HttpResponse(response.status_code, response.text)
