from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.core.backoff import jittered_backoff
from app.core.security_utils import utcnow
from app.db.models.ocr import Job, OcrRequest
from app.modules.ocr_requests import job_repository
from app.modules.ocr_requests.presenter import request_out
from app.modules.webhooks.payload import EVENT_REQUEST_COMPLETED, EVENT_REQUEST_FAILED
from app.modules.webhooks.service import build_terminal_delivery

SessionFactory = async_sessionmaker[AsyncSession]

OUTCOME_RETRIED = "retried"
OUTCOME_FAILED = "failed"
OUTCOME_COMPLETED = "completed"
OUTCOME_LOST = "lost"


def _event_data(request: OcrRequest, *, status: str) -> dict[str, object]:
    data = request_out(request)
    data["status"] = status
    return data


async def complete_processing(
    session_factory: SessionFactory,
    *,
    job_id: UUID,
    request_id: UUID,
    worker_id: str,
    result: dict[str, object],
) -> str:
    async with session_factory() as session:
        request = await session.get(OcrRequest, request_id)
        job = await session.get(Job, job_id)
        if request is None or job is None:
            return OUTCOME_LOST
        delivery = None
        if request.webhook_url:
            data = _event_data(request, status="completed")
            data["result"] = result
            delivery = build_terminal_delivery(
                request_id=request.id,
                job_id=job.id,
                webhook_url=request.webhook_url,
                event_type=EVENT_REQUEST_COMPLETED,
                data=data,
            )
        committed = await job_repository.complete_job(
            session,
            job_id=job_id,
            request_id=request_id,
            worker_id=worker_id,
            result=result,
            delivery=delivery,
        )
    return OUTCOME_COMPLETED if committed else OUTCOME_LOST


async def fail_processing(
    session_factory: SessionFactory,
    *,
    job_id: UUID,
    request_id: UUID,
    worker_id: str,
    error: dict[str, Any],
) -> str:
    async with session_factory() as session:
        job = await session.get(Job, job_id)
        request = await session.get(OcrRequest, request_id)
        if job is None or request is None:
            return OUTCOME_LOST

        if job.attempts < job.max_attempts:
            delay = jittered_backoff(
                job.attempts,
                base_seconds=settings.job_retry_base_seconds,
                cap_seconds=settings.job_retry_cap_seconds,
            )
            next_run_at = utcnow() + timedelta(seconds=delay)
            committed = await job_repository.retry_job(
                session,
                job_id=job_id,
                request_id=request_id,
                worker_id=worker_id,
                error=error,
                next_run_at=next_run_at,
            )
            return OUTCOME_RETRIED if committed else OUTCOME_LOST

        delivery = None
        if request.webhook_url:
            data = _event_data(request, status="failed")
            data["error"] = error
            delivery = build_terminal_delivery(
                request_id=request.id,
                job_id=job.id,
                webhook_url=request.webhook_url,
                event_type=EVENT_REQUEST_FAILED,
                data=data,
            )
        committed = await job_repository.fail_job(
            session,
            job_id=job_id,
            request_id=request_id,
            worker_id=worker_id,
            error=error,
            delivery=delivery,
        )
    return OUTCOME_FAILED if committed else OUTCOME_LOST
