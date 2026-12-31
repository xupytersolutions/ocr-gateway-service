from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security_utils import as_utc, utcnow
from app.db.models.ocr import OcrRequest

ACTIVE_STATUSES = frozenset({"queued", "processing"})


def processing_signature(
    *, profile: str, language_hint: str | None, max_pages: int
) -> dict[str, object]:
    return {
        "profile": profile,
        "language_hint": language_hint,
        "max_pages": max_pages,
        "provider": settings.ocr_provider,
    }


def _matches_signature(row: OcrRequest, signature: dict[str, object]) -> bool:
    payload = row.payload or {}
    return all(payload.get(key) == value for key, value in signature.items())


async def find_content_duplicate(
    session: AsyncSession,
    application_id: UUID,
    content_hash: str,
    signature: dict[str, object],
    *,
    webhook_url: str | None,
) -> OcrRequest | None:
    """Return a reusable request with identical content + processing options.

    Active duplicates always collapse (concurrent retries without an
    idempotency key); completed results are reused only inside the
    configured dedupe window. Failed requests and requests targeting a
    different webhook endpoint are never reused.
    """
    stmt = (
        select(OcrRequest)
        .where(
            OcrRequest.application_id == application_id,
            OcrRequest.content_hash == content_hash,
        )
        .order_by(OcrRequest.created_at.desc())
        .limit(20)
    )
    rows = list((await session.execute(stmt)).scalars().all())

    def reusable(row: OcrRequest) -> bool:
        return row.webhook_url == webhook_url and _matches_signature(row, signature)

    for row in rows:
        if row.status in ACTIVE_STATUSES and reusable(row):
            return row

    if settings.content_dedupe_ttl_hours <= 0:
        return None
    cutoff = utcnow() - timedelta(hours=settings.content_dedupe_ttl_hours)
    for row in rows:
        if row.status == "completed" and as_utc(row.created_at) >= cutoff and reusable(row):
            return row
    return None
