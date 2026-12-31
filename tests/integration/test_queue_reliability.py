# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.security_utils import utcnow
from app.db.models.ocr import Job, OcrRequest, WebhookDelivery
from app.modules.ocr_requests import completion, job_repository
from tests.integration.helpers import create_app_key, run_job_once, submit_ocr


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


async def _claim(factory: Any, worker: str) -> UUID | None:
    async with factory() as session:
        job = await job_repository.claim_next_job(session, worker, 300)
        return job.id if job else None


async def _expire_lease(factory: Any, job_id: UUID) -> None:
    async with factory() as session:
        job = await session.get(Job, job_id)
        assert job is not None
        job.lease_expires_at = utcnow() - timedelta(seconds=1)
        await session.commit()


async def _reclaim(factory: Any) -> int:
    async with factory() as session:
        return await job_repository.reclaim_expired_jobs(session)


async def _complete(factory: Any, job_id: UUID, request_id: UUID, worker: str) -> str:
    return await completion.complete_processing(
        factory,
        job_id=job_id,
        request_id=request_id,
        worker_id=worker,
        result={"text": "recovered"},
    )


async def _state(factory: Any, request_id: str) -> tuple[int, str, int]:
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


def test_expired_lease_is_reclaimed_and_processed_by_new_worker(
    client: TestClient,
) -> None:
    key = create_app_key(client)
    resp = submit_ocr(client, key)
    request_id = resp.json()["data"]["id"]

    job_id = _run(_claim(client.session_factory, "worker-A"))  # type: ignore[attr-defined]
    assert job_id is not None
    _run(_expire_lease(client.session_factory, job_id))  # type: ignore[attr-defined]

    assert _run(_reclaim(client.session_factory)) == 1  # type: ignore[attr-defined]
    reclaimed_id = _run(_claim(client.session_factory, "worker-B"))  # type: ignore[attr-defined]
    assert reclaimed_id == job_id

    outcome = _run(
        _complete(client.session_factory, job_id, UUID(request_id), "worker-B")  # type: ignore[attr-defined]
    )
    assert outcome == completion.OUTCOME_COMPLETED

    job_count, status, _ = _run(_state(client.session_factory, request_id))  # type: ignore[attr-defined]
    assert job_count == 1
    assert status == "completed"


def test_stale_worker_completion_is_fenced_and_webhook_enqueued_once(
    client: TestClient,
) -> None:
    key = create_app_key(client)
    resp = submit_ocr(client, key, webhook_url="https://hooks.example.com/ocr")
    request_id = resp.json()["data"]["id"]

    job_id = _run(_claim(client.session_factory, "worker-A"))  # type: ignore[attr-defined]
    assert job_id is not None
    _run(_expire_lease(client.session_factory, job_id))  # type: ignore[attr-defined]
    _run(_reclaim(client.session_factory))  # type: ignore[attr-defined]
    assert _run(_claim(client.session_factory, "worker-B")) == job_id  # type: ignore[attr-defined]

    stale = _run(
        _complete(client.session_factory, job_id, UUID(request_id), "worker-A")  # type: ignore[attr-defined]
    )
    assert stale == completion.OUTCOME_LOST

    fresh = _run(
        _complete(client.session_factory, job_id, UUID(request_id), "worker-B")  # type: ignore[attr-defined]
    )
    assert fresh == completion.OUTCOME_COMPLETED

    job_count, status, delivery_count = _run(
        _state(client.session_factory, request_id)  # type: ignore[attr-defined]
    )
    assert (job_count, status, delivery_count) == (1, "completed", 1)


def test_crashed_claimed_job_is_reclaimed_then_processor_completes_once(
    client: TestClient,
) -> None:
    key = create_app_key(client)
    resp = submit_ocr(client, key, webhook_url="https://hooks.example.com/ocr")
    request_id = resp.json()["data"]["id"]

    job_id = _run(_claim(client.session_factory, "crashed-worker"))  # type: ignore[attr-defined]
    assert job_id is not None
    _run(_expire_lease(client.session_factory, job_id))  # type: ignore[attr-defined]
    assert _run(_reclaim(client.session_factory)) == 1  # type: ignore[attr-defined]

    run_job_once(client.session_factory)  # type: ignore[attr-defined]

    job_count, status, delivery_count = _run(
        _state(client.session_factory, request_id)  # type: ignore[attr-defined]
    )
    assert job_count == 1
    assert status == "completed"
    assert delivery_count == 1
