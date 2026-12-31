from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models.enums import JobStatus
from app.db.models.ocr import Job, OcrRequest


async def get_by_idempotency(
    session: AsyncSession, application_id: UUID, idempotency_key: str
) -> OcrRequest | None:
    stmt = select(OcrRequest).where(
        OcrRequest.application_id == application_id,
        OcrRequest.idempotency_key == idempotency_key,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_request(
    session: AsyncSession, request_id: UUID, application_id: UUID
) -> OcrRequest | None:
    row = await session.get(OcrRequest, request_id)
    if row is None or row.application_id != application_id:
        return None
    return row


async def create_request_with_job(session: AsyncSession, row: OcrRequest) -> OcrRequest:
    session.add(row)
    await session.flush()
    session.add(
        Job(
            request_id=row.id,
            status=JobStatus.QUEUED.value,
            max_attempts=settings.job_max_attempts,
        )
    )
    await session.commit()
    await session.refresh(row)
    return row
