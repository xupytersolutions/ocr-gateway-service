import hashlib
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import ApiPrincipal
from app.core.errors import ConflictError, NotFoundError
from app.core.ssrf import validate_http_url_syntax
from app.db.models.ocr import OcrRequest
from app.modules.ocr import storage
from app.modules.ocr.errors import OcrBadRequestError
from app.modules.ocr.ingest import extension_for
from app.modules.ocr.languages import normalize_language_hint
from app.modules.ocr_requests import dedupe, repository
from app.modules.ocr_requests.presenter import RequestResult, request_out
from app.modules.ocr_requests.schemas import OcrCreateRequest
from app.modules.ocr_requests.source_loader import resolve_content, validate_document
from app.modules.ocr_requests.submission_replay import find_replay
from app.modules.ocr_requests.waiter import wait_for_completion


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
) -> RequestResult:
    max_bytes = principal.api_key.max_file_size_bytes or settings.max_upload_bytes
    if len(content) > max_bytes:
        raise OcrBadRequestError("Document exceeds size limit", "DOCUMENT_TOO_LARGE")
    max_pages = principal.api_key.max_pages or settings.max_pdf_pages
    fmt = validate_document(content, max_pages=max_pages)
    content_hash = hashlib.sha256(content).hexdigest()
    language_hint = normalize_language_hint(language_hint)
    if webhook_url:
        webhook_url = validate_http_url_syntax(webhook_url, allow_http=settings.url_allow_http)

    signature = dedupe.processing_signature(
        profile=profile, language_hint=language_hint, max_pages=max_pages
    )
    replay = await find_replay(
        session,
        principal,
        idempotency_key=idempotency_key,
        content_hash=content_hash,
        signature=signature,
        webhook_url=webhook_url,
        mode=mode,
        response_format=response_format,
    )
    if replay is not None:
        return replay

    row = _store_queued_request(
        principal,
        content,
        content_hash=content_hash,
        source_type=source_type,
        filename=filename,
        idempotency_key=idempotency_key,
        webhook_url=webhook_url,
        mode=mode,
        fmt=fmt,
        profile=profile,
        language_hint=language_hint,
        max_pages=max_pages,
    )
    recovered = await _create_or_recover_request(
        session,
        row,
        principal=principal,
        idempotency_key=idempotency_key,
        content_hash=content_hash,
        response_format=response_format,
    )
    if recovered is not None:
        return recovered

    return await _respond_after_create(
        session,
        row,
        mode=mode,
        webhook_url=webhook_url,
        response_format=response_format,
    )


def _store_queued_request(
    principal: ApiPrincipal,
    content: bytes,
    *,
    content_hash: str,
    source_type: str,
    filename: str | None,
    idempotency_key: str | None,
    webhook_url: str | None,
    mode: Literal["sync", "async"],
    fmt: str,
    profile: str,
    language_hint: str | None,
    max_pages: int,
) -> OcrRequest:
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
    return row


async def _create_or_recover_request(
    session: AsyncSession,
    row: OcrRequest,
    *,
    principal: ApiPrincipal,
    idempotency_key: str | None,
    content_hash: str,
    response_format: str,
) -> RequestResult | None:
    try:
        await repository.create_request_with_job(session, row)
    except IntegrityError as exc:
        await session.rollback()
        storage.delete_request_files(row.id)
        if not idempotency_key:
            raise exc
        found = await repository.get_by_idempotency(
            session, principal.application.id, idempotency_key
        )
        if found is None:
            raise exc
        if found.content_hash and found.content_hash != content_hash:
            raise ConflictError(
                "IDEMPOTENCY_CONFLICT",
                "Idempotency key was already used with different content",
            ) from None
        return RequestResult(
            data=request_out(found, response_format=response_format),
            idempotent=True,
        )
    return None


async def _respond_after_create(
    session: AsyncSession,
    row: OcrRequest,
    *,
    mode: Literal["sync", "async"],
    webhook_url: str | None,
    response_format: str,
) -> RequestResult:
    if mode == "async":
        return RequestResult(data=request_out(row, response_format=response_format))
    return await wait_for_completion(
        session, row, has_webhook=bool(webhook_url), response_format=response_format
    )


async def submit_request(
    session: AsyncSession, principal: ApiPrincipal, payload: OcrCreateRequest
) -> RequestResult:
    max_bytes = principal.api_key.max_file_size_bytes or settings.max_upload_bytes
    content, source_type = await resolve_content(payload, max_bytes=max_bytes)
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
    return request_out(row, response_format=response_format)
