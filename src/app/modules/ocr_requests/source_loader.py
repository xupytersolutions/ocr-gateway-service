from __future__ import annotations

import base64

import httpx

from app.config import settings
from app.core.ssrf import validate_public_http_url
from app.modules.ocr.errors import OcrBadRequestError, UrlFetchError
from app.modules.ocr.ingest import assert_pdf_page_limit, detect_format
from app.modules.ocr_requests.schemas import OcrCreateRequest


async def fetch_url(url: str) -> bytes:
    safe = validate_public_http_url(url, allow_http=settings.url_allow_http)
    max_bytes = settings.url_fetch_max_bytes
    try:
        async with httpx.AsyncClient(
            timeout=settings.url_fetch_timeout_seconds,
            follow_redirects=False,
        ) as client:
            resp = await client.get(safe)
            resp.raise_for_status()
            content = resp.content
    except httpx.HTTPError as exc:
        raise UrlFetchError() from exc
    if len(content) > max_bytes:
        raise OcrBadRequestError("Fetched document exceeds size limit", "DOCUMENT_TOO_LARGE")
    return content


def decode_base64(value: str, max_bytes: int) -> bytes:
    try:
        raw = base64.b64decode(value, validate=True)
    except Exception as exc:
        raise OcrBadRequestError("content_base64 is not valid base64") from exc
    if len(raw) > max_bytes:
        raise OcrBadRequestError("Document exceeds size limit", "DOCUMENT_TOO_LARGE")
    return raw


async def resolve_content(payload: OcrCreateRequest, *, max_bytes: int) -> tuple[bytes, str]:
    if payload.source_type == "base64":
        if not payload.content_base64:
            raise OcrBadRequestError("content_base64 is required for base64 source")
        return decode_base64(payload.content_base64, max_bytes), "base64"
    if not payload.source_url:
        raise OcrBadRequestError("source_url is required for url source")
    return await fetch_url(payload.source_url), "url"


def validate_document(content: bytes, *, max_pages: int) -> str:
    fmt = detect_format(content)
    if fmt == "pdf":
        assert_pdf_page_limit(content, max_pages)
    return fmt
