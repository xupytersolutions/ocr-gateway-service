from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import ApiPrincipal, get_api_principal
from app.db.session import get_db_session
from app.modules.ocr.errors import OcrBadRequestError
from app.modules.ocr_requests.schemas import OcrCreateRequest, ResponseFormat
from app.modules.ocr_requests.service import get_request, submit_bytes, submit_request

router = APIRouter(prefix="/ocr/requests", tags=["ocr"])


@router.post("", status_code=201)
async def create_ocr_request(
    payload: OcrCreateRequest,
    principal: Annotated[ApiPrincipal, Depends(get_api_principal)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    return await submit_request(db, principal, payload)


@router.post("/upload", status_code=201)
async def upload_ocr_request(
    file: Annotated[UploadFile, File()],
    principal: Annotated[ApiPrincipal, Depends(get_api_principal)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    idempotency_key: Annotated[str | None, Form()] = None,
    webhook_url: Annotated[str | None, Form()] = None,
    mode: Annotated[Literal["sync", "async"], Form()] = "sync",
    profile: Annotated[Literal["auto", "none"], Form()] = "auto",
    language_hint: Annotated[str | None, Form()] = None,
    response_format: Annotated[ResponseFormat, Form()] = "full",
) -> dict[str, object]:
    max_bytes = principal.api_key.max_file_size_bytes or settings.max_upload_bytes
    content = await file.read()
    if len(content) > max_bytes:
        raise OcrBadRequestError("Document exceeds size limit", "DOCUMENT_TOO_LARGE")
    return await submit_bytes(
        db,
        principal,
        content,
        source_type="upload",
        filename=file.filename,
        idempotency_key=idempotency_key,
        webhook_url=webhook_url,
        mode=mode,
        profile=profile,
        language_hint=language_hint,
        response_format=response_format,
    )


@router.get("/{request_id}")
async def get_ocr_request(
    request_id: UUID,
    principal: Annotated[ApiPrincipal, Depends(get_api_principal)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    format: Annotated[ResponseFormat, Query()] = "full",
) -> dict[str, object]:
    return await get_request(db, principal, request_id, response_format=format)
