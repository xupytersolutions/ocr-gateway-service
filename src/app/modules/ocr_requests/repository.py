from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security_utils import utcnow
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
    session.add(Job(request_id=row.id, status=JobStatus.QUEUED.value))
    await session.commit()
    await session.refresh(row)
    return row


async def claim_next_job(session: AsyncSession, worker_id: str, lease_seconds: int) -> Job | None:
    now = utcnow()
    stmt = (
        select(Job)
        .where(
            Job.status == JobStatus.QUEUED.value,
            (Job.next_run_at.is_(None)) | (Job.next_run_at <= now),
        )
        .order_by(Job.created_at)
        .limit(1)
    )
    bind = session.get_bind()
    if bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    job = (await session.execute(stmt)).scalar_one_or_none()
    if job is None:
        return None
    job.status = JobStatus.PROCESSING.value
    job.attempts += 1
    job.lease_owner = worker_id
    job.lease_expires_at = now + timedelta(seconds=lease_seconds)
    job.last_heartbeat_at = now
    job.started_at = now
    request = await session.get(OcrRequest, job.request_id)
    if request is not None:
        request.status = JobStatus.PROCESSING.value
    await session.commit()
    await session.refresh(job)
    return job


async def complete_job(session: AsyncSession, job: Job, result: dict[str, object]) -> None:
    now = utcnow()
    job.status = JobStatus.COMPLETED.value
    job.finished_at = now
    job.lease_owner = None
    job.lease_expires_at = None
    request = await session.get(OcrRequest, job.request_id)
    if request is not None:
        request.status = JobStatus.COMPLETED.value
        request.result = result
        request.error = None
    await session.commit()


async def fail_job(session: AsyncSession, job: Job, error: dict[str, object]) -> bool:
    """Returns True when the job exhausted attempts and is finally failed."""
    now = utcnow()
    request = await session.get(OcrRequest, job.request_id)
    if job.attempts < job.max_attempts:
        job.status = JobStatus.QUEUED.value
        job.next_run_at = now + timedelta(seconds=5 * job.attempts)
        job.lease_owner = None
        job.lease_expires_at = None
        job.error = error
        if request is not None:
            request.status = JobStatus.QUEUED.value
            request.error = error
        await session.commit()
        return False
    job.status = JobStatus.FAILED.value
    job.finished_at = now
    job.lease_owner = None
    job.lease_expires_at = None
    job.error = error
    if request is not None:
        request.status = JobStatus.FAILED.value
        request.error = error
    await session.commit()
    return True
