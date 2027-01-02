# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.time_utils import utcnow
from app.db.models.ocr import Job, OcrRequest, WebhookDelivery, WorkerHeartbeat
from app.db.models.request_log import ApiRequestLog

API = "/api/v1"


async def _add_rows(client: TestClient, rows: list[Any]) -> None:
    async with client.session_factory() as session:  # type: ignore[attr-defined]
        session.add_all(rows)
        await session.commit()


def create_app_with_key(client: TestClient, csrf: str, name: str) -> tuple[str, str]:
    app = client.post(
        f"{API}/admin/applications",
        json={"name": name},
        headers={"X-CSRF-Token": csrf},
    )
    assert app.status_code == 201, app.text
    app_id = app.json()["data"]["id"]
    key = client.post(
        f"{API}/admin/applications/{app_id}/keys",
        json={"name": "primary"},
        headers={"X-CSRF-Token": csrf},
    )
    assert key.status_code == 201, key.text
    return app_id, key.json()["data"]["key"]


def insert_logs(client: TestClient, rows: list[ApiRequestLog]) -> None:
    asyncio.run(_add_rows(client, rows))


def make_log(
    *,
    app_id: UUID | None,
    status: int,
    latency: float,
    created_at: datetime,
    path: str = "/api/v1/ocr/requests",
) -> ApiRequestLog:
    return ApiRequestLog(
        id=uuid4(),
        application_id=app_id,
        method="POST" if path.endswith("requests") else "GET",
        path=path,
        status_code=status,
        latency_ms=latency,
        request_id=None,
        created_at=created_at,
    )


async def _load_logs(client: TestClient) -> list[ApiRequestLog]:
    async with client.session_factory() as session:  # type: ignore[attr-defined]
        rows = await session.execute(select(ApiRequestLog).order_by(ApiRequestLog.created_at))
        return list(rows.scalars().all())


def captured_logs(client: TestClient) -> list[ApiRequestLog]:
    return asyncio.run(_load_logs(client))


def build_ocr_fixture_rows(app_a: UUID, app_b: UUID) -> list[Any]:
    now = utcnow()
    old = now - timedelta(hours=2)
    req_a_failed = OcrRequest(
        id=uuid4(), application_id=app_a, status="failed", mode="async", created_at=now
    )
    req_a_done = OcrRequest(
        id=uuid4(), application_id=app_a, status="completed", mode="async", created_at=now
    )
    req_b_done = OcrRequest(
        id=uuid4(), application_id=app_b, status="completed", mode="async", created_at=now
    )
    job_a_queued = Job(id=uuid4(), request_id=req_a_done.id, status="queued")
    job_a_processing = Job(id=uuid4(), request_id=req_a_done.id, status="processing")
    job_a_completed = Job(id=uuid4(), request_id=req_a_done.id, status="completed", finished_at=now)
    job_a_failed = Job(id=uuid4(), request_id=req_a_failed.id, status="failed", finished_at=now)
    job_a_dead = Job(id=uuid4(), request_id=req_a_failed.id, status="dead", finished_at=now)
    job_b_old = Job(id=uuid4(), request_id=req_b_done.id, status="completed", finished_at=old)
    deliveries = [
        WebhookDelivery(
            id=uuid4(),
            event_id=f"evt_{uuid4().hex}",
            event_type="ocr.request.completed",
            job_id=job_a_completed.id,
            url="https://hooks.example/a",
            status="pending",
        ),
        WebhookDelivery(
            id=uuid4(),
            event_id=f"evt_{uuid4().hex}",
            event_type="ocr.request.failed",
            job_id=job_a_failed.id,
            url="https://hooks.example/a",
            status="failed",
        ),
        WebhookDelivery(
            id=uuid4(),
            event_id=f"evt_{uuid4().hex}",
            event_type="ocr.request.failed",
            job_id=job_a_dead.id,
            url="https://hooks.example/a",
            status="dead",
        ),
        WebhookDelivery(
            id=uuid4(),
            event_id=f"evt_{uuid4().hex}",
            event_type="ocr.request.completed",
            job_id=job_b_old.id,
            url="https://hooks.example/b",
            status="pending",
        ),
    ]
    heartbeats = [
        WorkerHeartbeat(worker_id="online", status="ready", last_heartbeat_at=utcnow()),
        WorkerHeartbeat(
            worker_id="stale",
            status="ready",
            last_heartbeat_at=utcnow() - timedelta(seconds=120),
        ),
    ]
    return [
        req_a_failed,
        req_a_done,
        req_b_done,
        job_a_queued,
        job_a_processing,
        job_a_completed,
        job_a_failed,
        job_a_dead,
        job_b_old,
        *deliveries,
        *heartbeats,
    ]


def insert_ocr_fixture(client: TestClient, app_a: UUID, app_b: UUID) -> None:
    asyncio.run(_add_rows(client, build_ocr_fixture_rows(app_a, app_b)))
