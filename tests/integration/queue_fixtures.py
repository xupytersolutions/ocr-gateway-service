# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select

from app.core.time_utils import utcnow
from app.db.models.ocr import Job, OcrRequest, WebhookDelivery
from app.modules.ocr_requests import completion, job_repository


def run(coro: Any) -> Any:
    return asyncio.run(coro)


async def claim(factory: Any, worker: str) -> UUID | None:
    async with factory() as session:
        job = await job_repository.claim_next_job(session, worker, 300)
        return job.id if job else None


async def expire_lease(factory: Any, job_id: UUID) -> None:
    async with factory() as session:
        job = await session.get(Job, job_id)
        assert job is not None
        job.lease_expires_at = utcnow() - timedelta(seconds=1)
        await session.commit()


async def reclaim(factory: Any) -> int:
    async with factory() as session:
        return await job_repository.reclaim_expired_jobs(session)


async def complete(factory: Any, job_id: UUID, request_id: UUID, worker: str) -> str:
    return await completion.complete_processing(
        factory,
        job_id=job_id,
        request_id=request_id,
        worker_id=worker,
        result={"text": "recovered"},
    )


async def state(factory: Any, request_id: str) -> tuple[int, str, int]:
    rid = UUID(request_id)
    async with factory() as session:
        jobs = (await session.execute(select(Job).where(Job.request_id == rid))).scalars().all()
        deliveries = (
            (
                await session.execute(
                    select(WebhookDelivery).where(WebhookDelivery.job_id.in_([j.id for j in jobs]))
                )
            )
            .scalars()
            .all()
        )
        request = await session.get(OcrRequest, rid)
        assert request is not None
        return len(jobs), request.status, len(deliveries)
