import asyncio
import base64
import hashlib
import time
from typing import Literal
from uuid import UUID, uuid4

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import ApiPrincipal
from app.core.errors import AppError, ConflictError, NotFoundError
from app.core.ssrf import validate_http_url_syntax, validate_public_http_url
from app.db.models.ocr import OcrRequest
from app.modules.ocr import storage
from app.modules.ocr.errors import OcrBadRequestError, OcrTimeoutError
from app.modules.ocr.ingest import assert_pdf_page_limit, detect_format, extension_for
from app.modules.ocr.languages import normalize_language_hint
from app.modules.ocr_requests import dedupe, repository
from app.modules.ocr_requests.presenter import request_out
from app.modules.ocr_requests.schemas import OcrCreateRequest

_TERMINAL = {"completed", "failed"}


async def _fetch_url(url: str) -> bytes:
    safe = validate_public_http_url(url, allow_http=settings.url_allow_http)
    max_bytes = settings.url_fetch_max_bytes
    async with httpx.AsyncClient(
        timeout=settings.url_fetch_timeout_seconds, follow_redirects=False
    ) as client:
        resp = await client.get(safe)
        resp.raise_for_status()
        content = resp.content
        if len(content) > max_bytes:
            raise OcrBadRequestError("Fetched document exceeds size limit", "DOCUMENT_TOO_LARGE")
        return content


def _decode_base64(value: str, max_bytes: int) -> bytes:
    try:
        raw = base64.b64decode(value, validate=True)
    except Exception as exc:
        raise OcrBadRequestError("content_base64 is not valid base64") from exc
    if len(raw) > max_bytes:
        raise OcrBadRequestError("Document exceeds size limit", "DOCUMENT_TOO_LARGE")
    return raw


async def _resolve_content(payload: OcrCreateRequest, *, max_bytes: int) -> tuple[bytes, str]:
    if payload.source_type == "base64":
        if not payload.content_base64:
            raise OcrBadRequestError("content_base64 is required for base64 source")
        return _decode_base64(payload.content_base64, max_bytes), "base64"
    if not payload.source_url:
        raise OcrBadRequestError("source_url is required for url source")
    return await _fetch_url(payload.source_url), "url"


def _validate_document(content: bytes, *, max_pages: int) -> str:
    fmt = detect_format(content)
    if fmt == "pdf":
        assert_pdf_page_limit(content, max_pages)
    return fmt


async def _wait_for_completion(
    session: AsyncSession,
    row: OcrRequest,
    *,
    has_webhook: bool,
    idempotent: bool = False,
    deduped_by: str | None = None,
    response_format: str = "full",
) -> dict[str, object]:
    deadline = time.monotonic() + settings.sync_timeout_seconds
    current = row
    while current.status not in _TERMINAL and time.monotonic() < deadline:
        await asyncio.sleep(settings.sync_poll_interval_seconds)
        await session.refresh(current)
    meta: dict[str, object] = {"idempotent": idempotent}
    if deduped_by is not None:
        meta["deduped_by"] = deduped_by
    if current.status == "completed":
        return {"data": request_out(current, response_format=response_format), "meta": meta}
    if current.status == "failed":
        error = current.error or {}
        code = str(error.get("code", "PROVIDER_ERROR"))
        message = str(error.get("message", "OCR processing failed"))
        status_code = int(error.get("status_code", 502))  # pyright: ignore[reportArgumentType]
        raise AppError(code=code, message=message, status_code=status_code)
    if has_webhook:
        meta["async_converted"] = True
        return {"data": request_out(current, response_format=response_format), "meta": meta}
    raise OcrTimeoutError()


async def submit_bytes(
    session: AsyncSession,
    principal: ApiPrincipal,
    content: bytes,
    *,
    source_type: str,
    filename: str | None,
    idempotency_key: str | None,
    webhook_url: str | None,
    mode: Literal["sync", "async"],
    profile: str = "auto",
    language_hint: str | None = None,
    response_format: str = "full",
) -> dict[str, object]:
    max_bytes = principal.api_key.max_file_size_bytes or settings.max_upload_bytes
    if len(content) > max_bytes:
        raise OcrBadRequestError("Document exceeds size limit", "DOCUMENT_TOO_LARGE")
    max_pages = principal.api_key.max_pages or settings.max_pdf_pages
    fmt = _validate_document(content, max_pages=max_pages)
    content_hash = hashlib.sha256(content).hexdigest()
    language_hint = normalize_language_hint(language_hint)
    if webhook_url:
        webhook_url = validate_http_url_syntax(webhook_url, allow_http=settings.url_allow_http)

    signature = dedupe.processing_signature(
        profile=profile, language_hint=language_hint, max_pages=max_pages
    )

    if idempotency_key:
        existing = await repository.get_by_idempotency(
            session, principal.application.id, idempotency_key
        )
        if existing is not None:
            if existing.content_hash and existing.content_hash != content_hash:
                raise ConflictError(
                    "IDEMPOTENCY_CONFLICT",
                    "Idempotency key was already used with different content",
                )
            if mode == "sync" and existing.status not in _TERMINAL:
                return await _wait_for_completion(
                    session,
                    existing,
                    has_webhook=bool(existing.webhook_url),
                    idempotent=True,
                    response_format=response_format,
                )
            if mode == "sync" and existing.status == "failed":
                return await _wait_for_completion(
                    session,
                    existing,
                    has_webhook=False,
                    idempotent=True,
                    response_format=response_format,
                )
            return {
                "data": request_out(existing, response_format=response_format),
                "meta": {"idempotent": True},
            }
    else:
        duplicate = await dedupe.find_content_duplicate(
            session,
            principal.application.id,
            content_hash,
            signature,
            webhook_url=webhook_url,
        )
        if duplicate is not None:
            if mode == "sync" and duplicate.status not in _TERMINAL:
                return await _wait_for_completion(
                    session,
                    duplicate,
                    has_webhook=bool(duplicate.webhook_url),
                    idempotent=True,
                    deduped_by="content_hash",
                    response_format=response_format,
                )
            return {
                "data": request_out(duplicate, response_format=response_format),
                "meta": {"idempotent": True, "deduped_by": "content_hash"},
            }

    row = OcrRequest(
        id=uuid4(),
        application_id=principal.application.id,
        api_key_id=principal.api_key.id,
        idempotency_key=idempotency_key,
        content_hash=content_hash,
        status="queued",
        mode=mode,
        source_type=source_type,
        filename=filename,
        webhook_url=webhook_url,
    )
    temp_path = storage.save_document(row.id, content, extension_for(fmt))
    row.payload = {
        "source_type": source_type,
        "format": fmt,
        "temp_path": temp_path,
        "profile": profile,
        "language_hint": language_hint,
        "max_pages": max_pages,
        "provider": settings.ocr_provider,
    }
    try:
        await repository.create_request_with_job(session, row)
    except IntegrityError:
        await session.rollback()
        storage.delete_request_files(row.id)
        if not idempotency_key:
            raise
        found = await repository.get_by_idempotency(
            session, principal.application.id, idempotency_key
        )
        if found is None:
            raise
        if found.content_hash and found.content_hash != content_hash:
            raise ConflictError(
                "IDEMPOTENCY_CONFLICT",
                "Idempotency key was already used with different content",
            ) from None
        return {
            "data": request_out(found, response_format=response_format),
            "meta": {"idempotent": True},
        }

    if mode == "async":
        return {
            "data": request_out(row, response_format=response_format),
            "meta": {"idempotent": False},
        }
    return await _wait_for_completion(
        session, row, has_webhook=bool(webhook_url), response_format=response_format
    )


async def submit_request(
    session: AsyncSession, principal: ApiPrincipal, payload: OcrCreateRequest
) -> dict[str, object]:
    max_bytes = principal.api_key.max_file_size_bytes or settings.max_upload_bytes
    content, source_type = await _resolve_content(payload, max_bytes=max_bytes)
    return await submit_bytes(
        session,
        principal,
        content,
        source_type=source_type,
        filename=payload.filename,
        idempotency_key=payload.idempotency_key,
        webhook_url=str(payload.webhook_url) if payload.webhook_url else None,
        mode=payload.mode,
        profile=payload.profile,
        language_hint=payload.language_hint,
        response_format=payload.response_format,
    )


async def get_request(
    session: AsyncSession,
    principal: ApiPrincipal,
    request_id: UUID,
    *,
    response_format: str = "full",
) -> dict[str, object]:
    row = await repository.get_request(session, request_id, principal.application.id)
    if row is None:
        raise NotFoundError("OCR request not found")
    return {"data": request_out(row, response_format=response_format), "meta": {}}
