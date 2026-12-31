from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security_utils import utcnow
from app.db.models.enums import JobStatus
from app.db.models.ocr import Job, OcrRequest, WebhookDelivery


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
    if session.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    job = (await session.execute(stmt)).scalar_one_or_none()
    if job is None:
        return None
    job.status = JobStatus.PROCESSING.value
    job.attempts += 1
    job.lease_owner = worker_id
    job.lease_expires_at = now + timedelta(seconds=lease_seconds)
    job.last_heartbeat_at = now
    if job.started_at is None:
        job.started_at = now
    request = await session.get(OcrRequest, job.request_id)
    if request is not None:
        request.status = JobStatus.PROCESSING.value
    await session.commit()
    await session.refresh(job)
    return job


async def heartbeat_job(
    session: AsyncSession, job_id: UUID, worker_id: str, lease_seconds: int
) -> bool:
    now = utcnow()
    stmt = (
        update(Job)
        .where(
            Job.id == job_id,
            Job.status == JobStatus.PROCESSING.value,
            Job.lease_owner == worker_id,
        )
        .values(
            last_heartbeat_at=now,
            lease_expires_at=now + timedelta(seconds=lease_seconds),
        )
        .returning(Job.id)
    )
    result = await session.execute(stmt)
    await session.commit()
    return result.scalar_one_or_none() is not None


async def reclaim_expired_jobs(session: AsyncSession) -> int:
    now = utcnow()
    expired = (
        (
            await session.execute(
                select(Job).where(
                    Job.status == JobStatus.PROCESSING.value,
                    Job.lease_expires_at.is_not(None),
                    Job.lease_expires_at < now,
                )
            )
        )
        .scalars()
        .all()
    )
    if not expired:
        return 0
    job_ids = [job.id for job in expired]
    request_ids = [job.request_id for job in expired]
    await session.execute(
        update(Job)
        .where(Job.id.in_(job_ids))
        .values(
            status=JobStatus.QUEUED.value,
            lease_owner=None,
            lease_expires_at=None,
            next_run_at=now,
        )
    )
    await session.execute(
        update(OcrRequest)
        .where(
            OcrRequest.id.in_(request_ids),
            OcrRequest.status == JobStatus.PROCESSING.value,
        )
        .values(status=JobStatus.QUEUED.value)
    )
    await session.commit()
    return len(expired)


async def complete_job(
    session: AsyncSession,
    *,
    job_id: UUID,
    request_id: UUID,
    worker_id: str,
    result: dict[str, object],
    delivery: WebhookDelivery | None = None,
) -> bool:
    now = utcnow()
    fenced = await session.execute(
        update(Job)
        .where(
            Job.id == job_id,
            Job.status == JobStatus.PROCESSING.value,
            Job.lease_owner == worker_id,
        )
        .values(
            status=JobStatus.COMPLETED.value,
            finished_at=now,
            lease_owner=None,
            lease_expires_at=None,
        )
        .returning(Job.id)
    )
    if fenced.scalar_one_or_none() is None:
        await session.rollback()
        return False
    request = await session.get(OcrRequest, request_id)
    if request is not None:
        request.status = JobStatus.COMPLETED.value
        request.result = result
        request.error = None
    if delivery is not None:
        session.add(delivery)
    await session.commit()
    return True


async def retry_job(
    session: AsyncSession,
    *,
    job_id: UUID,
    request_id: UUID,
    worker_id: str,
    error: dict[str, object],
    next_run_at: datetime,
) -> bool:
    fenced = await session.execute(
        update(Job)
        .where(
            Job.id == job_id,
            Job.status == JobStatus.PROCESSING.value,
            Job.lease_owner == worker_id,
        )
        .values(
            status=JobStatus.QUEUED.value,
            lease_owner=None,
            lease_expires_at=None,
            next_run_at=next_run_at,
            error=error,
        )
        .returning(Job.id)
    )
    if fenced.scalar_one_or_none() is None:
        await session.rollback()
        return False
    request = await session.get(OcrRequest, request_id)
    if request is not None:
        request.status = JobStatus.QUEUED.value
        request.error = error
    await session.commit()
    return True


async def fail_job(
    session: AsyncSession,
    *,
    job_id: UUID,
    request_id: UUID,
    worker_id: str,
    error: dict[str, object],
    delivery: WebhookDelivery | None = None,
) -> bool:
    now = utcnow()
    fenced = await session.execute(
        update(Job)
        .where(
            Job.id == job_id,
            Job.status == JobStatus.PROCESSING.value,
            Job.lease_owner == worker_id,
        )
        .values(
            status=JobStatus.FAILED.value,
            finished_at=now,
            lease_owner=None,
            lease_expires_at=None,
            error=error,
        )
        .returning(Job.id)
    )
    if fenced.scalar_one_or_none() is None:
        await session.rollback()
        return False
    request = await session.get(OcrRequest, request_id)
    if request is not None:
        request.status = JobStatus.FAILED.value
        request.error = error
    if delivery is not None:
        session.add(delivery)
    await session.commit()
    return True
