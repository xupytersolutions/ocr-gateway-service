from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.enums import JobStatus, WebhookDeliveryStatus
from app.db.models.ocr import Job, OcrRequest, WebhookDelivery, WorkerHeartbeat

WORKER_ONLINE_WINDOW = timedelta(seconds=60)
FAILED_JOB_STATUSES = (JobStatus.FAILED.value, JobStatus.DEAD.value)


async def get_job_details(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    application_id: UUID | None = None,
) -> dict[str, int]:
    in_window = (Job.finished_at >= start) & (Job.finished_at <= end)
    completed = case(((Job.status == JobStatus.COMPLETED.value) & in_window, 1), else_=0)
    failed = case((Job.status.in_(FAILED_JOB_STATUSES) & in_window, 1), else_=0)
    stmt = select(
        func.coalesce(func.sum(case((Job.status == JobStatus.QUEUED.value, 1), else_=0)), 0),
        func.coalesce(func.sum(case((Job.status == JobStatus.PROCESSING.value, 1), else_=0)), 0),
        func.coalesce(func.sum(completed), 0),
        func.coalesce(func.sum(failed), 0),
    ).select_from(Job)
    if application_id is not None:
        stmt = stmt.join(OcrRequest, Job.request_id == OcrRequest.id).where(
            OcrRequest.application_id == application_id
        )
    row = (await session.execute(stmt)).one()
    return {
        "queued": int(row[0]),
        "processing": int(row[1]),
        "completed": int(row[2]),
        "failed": int(row[3]),
    }


async def get_webhook_details(
    session: AsyncSession, application_id: UUID | None = None
) -> dict[str, int]:
    stmt = select(WebhookDelivery.status, func.count(WebhookDelivery.id)).select_from(
        WebhookDelivery
    )
    if application_id is not None:
        stmt = (
            stmt.join(Job, WebhookDelivery.job_id == Job.id)
            .join(OcrRequest, Job.request_id == OcrRequest.id)
            .where(OcrRequest.application_id == application_id)
        )
    stmt = stmt.group_by(WebhookDelivery.status)
    counts = {str(row[0]): int(row[1]) for row in (await session.execute(stmt)).all()}
    return {
        "pending": counts.get(WebhookDeliveryStatus.PENDING.value, 0),
        "failed": counts.get(WebhookDeliveryStatus.FAILED.value, 0),
        "dead": counts.get(WebhookDeliveryStatus.DEAD.value, 0),
    }


async def get_workers_online(session: AsyncSession, now: datetime) -> int:
    cutoff = now - WORKER_ONLINE_WINDOW
    stmt = select(func.count(WorkerHeartbeat.worker_id)).where(
        WorkerHeartbeat.last_heartbeat_at >= cutoff
    )
    total = await session.scalar(stmt)
    return int(total or 0)


async def get_ocr_counts(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    application_id: UUID | None = None,
) -> dict[str, int]:
    conditions: list[Any] = [
        OcrRequest.created_at >= start,
        OcrRequest.created_at <= end,
    ]
    if application_id is not None:
        conditions.append(OcrRequest.application_id == application_id)
    stmt = select(
        func.count(OcrRequest.id),
        func.coalesce(func.sum(case((OcrRequest.status == JobStatus.FAILED.value, 1), else_=0)), 0),
    ).where(*conditions)
    row = (await session.execute(stmt)).one()
    return {"ocr_requests": int(row[0]), "failed_requests": int(row[1])}


async def get_app_ocr_counts(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    app_ids: list[UUID],
) -> dict[UUID, dict[str, int]]:
    if not app_ids:
        return {}
    stmt = (
        select(
            OcrRequest.application_id,
            func.count(OcrRequest.id),
            func.coalesce(
                func.sum(case((OcrRequest.status == JobStatus.FAILED.value, 1), else_=0)), 0
            ),
        )
        .where(
            OcrRequest.created_at >= start,
            OcrRequest.created_at <= end,
            OcrRequest.application_id.in_(app_ids),
        )
        .group_by(OcrRequest.application_id)
    )
    rows = (await session.execute(stmt)).all()
    return {row[0]: {"ocr_requests": int(row[1]), "failed_requests": int(row[2])} for row in rows}


async def get_app_job_counts(
    session: AsyncSession, app_ids: list[UUID]
) -> dict[UUID, dict[str, int]]:
    if not app_ids:
        return {}
    stmt = (
        select(OcrRequest.application_id, Job.status, func.count(Job.id))
        .join(Job, Job.request_id == OcrRequest.id)
        .where(
            OcrRequest.application_id.in_(app_ids),
            Job.status.in_([JobStatus.QUEUED.value, JobStatus.PROCESSING.value]),
        )
        .group_by(OcrRequest.application_id, Job.status)
    )
    result: dict[UUID, dict[str, int]] = {}
    for app_id, status, count in (await session.execute(stmt)).all():
        entry = result.setdefault(app_id, {"queued_jobs": 0, "processing_jobs": 0})
        key = "queued_jobs" if status == JobStatus.QUEUED.value else "processing_jobs"
        entry[key] = int(count)
    return result
