import base64
import hashlib
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import ApiPrincipal, get_api_principal
from app.core.errors import AppError, NotFoundError
from app.core.ssrf import validate_public_http_url
from app.db.models.ocr import OcrRequest
from app.db.session import get_db_session
from app.modules.ocr_requests.schemas import OcrCreateRequest

router = APIRouter(prefix="/ocr/requests", tags=["ocr"])


class BadRequestError(AppError):
    def __init__(self, message: str, code: str = "BAD_REQUEST"):
        super().__init__(code=code, message=message, status_code=400)


def _out(row: OcrRequest) -> dict[str, object]:
    return {
        "id": str(row.id),
        "status": row.status,
        "mode": row.mode,
        "application_id": str(row.application_id),
        "idempotency_key": row.idempotency_key,
        "filename": row.filename,
        "error": row.error,
    }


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
            raise BadRequestError("Fetched document exceeds size limit", "DOCUMENT_TOO_LARGE")
        return content


def _decode_base64(value: str, max_bytes: int) -> bytes:
    try:
        raw = base64.b64decode(value, validate=True)
    except Exception as exc:
        raise BadRequestError("content_base64 is not valid base64") from exc
    if len(raw) > max_bytes:
        raise BadRequestError("Document exceeds size limit", "DOCUMENT_TOO_LARGE")
    return raw


async def _resolve_content(
    payload: OcrCreateRequest, *, max_bytes: int
) -> tuple[bytes | None, str]:
    if payload.source_type == "base64":
        if not payload.content_base64:
            raise BadRequestError("content_base64 is required for base64 source")
        return _decode_base64(payload.content_base64, max_bytes), "base64"
    if not payload.source_url:
        raise BadRequestError("source_url is required for url source")
    return await _fetch_url(payload.source_url), "url"


@router.post("", status_code=201)
async def create_ocr_request(
    payload: OcrCreateRequest,
    principal: Annotated[ApiPrincipal, Depends(get_api_principal)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    max_bytes = principal.api_key.max_file_size_bytes or settings.max_upload_bytes
    content, source_type = await _resolve_content(payload, max_bytes=max_bytes)
    content_hash = hashlib.sha256(content).hexdigest() if content is not None else None

    if payload.idempotency_key:
        existing = (
            await db.execute(
                select(OcrRequest).where(
                    OcrRequest.application_id == principal.application.id,
                    OcrRequest.idempotency_key == payload.idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return {"data": _out(existing), "meta": {"idempotent": True}}

    row = OcrRequest(
        application_id=principal.application.id,
        api_key_id=principal.api_key.id,
        idempotency_key=payload.idempotency_key,
        content_hash=content_hash,
        status="queued" if payload.mode == "async" else "accepted",
        mode=payload.mode,
        source_type=source_type,
        filename=payload.filename,
        webhook_url=str(payload.webhook_url) if payload.webhook_url else None,
        payload={"source_type": source_type, "has_content": content is not None},
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        existing = (
            await db.execute(
                select(OcrRequest).where(
                    OcrRequest.application_id == principal.application.id,
                    OcrRequest.idempotency_key == payload.idempotency_key,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            raise
        return {"data": _out(existing), "meta": {"idempotent": True}}
    await db.refresh(row)
    return {"data": _out(row), "meta": {"idempotent": False}}


@router.get("/{request_id}")
async def get_ocr_request(
    request_id: UUID,
    principal: Annotated[ApiPrincipal, Depends(get_api_principal)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    row = await db.get(OcrRequest, request_id)
    if row is None or row.application_id != principal.application.id:
        raise NotFoundError("OCR request not found")
    return {"data": _out(row), "meta": {}}
