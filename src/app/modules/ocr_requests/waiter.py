from __future__ import annotations

import asyncio
import time

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.errors import AppError
from app.db.models.ocr import OcrRequest
from app.modules.ocr.errors import OcrTimeoutError
from app.modules.ocr_requests.presenter import RequestResult, request_out

TERMINAL_STATUSES = {"completed", "failed"}


async def wait_for_completion(
    session: AsyncSession,
    row: OcrRequest,
    *,
    has_webhook: bool,
    idempotent: bool = False,
    deduped_by: str | None = None,
    response_format: str = "full",
) -> RequestResult:
    deadline = time.monotonic() + settings.sync_timeout_seconds
    current = row
    while current.status not in TERMINAL_STATUSES and time.monotonic() < deadline:
        await asyncio.sleep(settings.sync_poll_interval_seconds)
        await session.refresh(current)

    if current.status == "completed":
        return RequestResult(
            data=request_out(current, response_format=response_format),
            idempotent=idempotent,
            deduped_by=deduped_by,
        )
    if current.status == "failed":
        error = current.error or {}
        code = str(error.get("code", "PROVIDER_ERROR"))
        message = str(error.get("message", "OCR processing failed"))
        status_code = int(error.get("status_code", 502))  # pyright: ignore[reportArgumentType]
        raise AppError(code=code, message=message, status_code=status_code)
    if has_webhook:
        return RequestResult(
            data=request_out(current, response_format=response_format),
            idempotent=idempotent,
            deduped_by=deduped_by,
            async_converted=True,
        )
    raise OcrTimeoutError()
