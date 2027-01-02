# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import settings
from app.core.security_utils import utcnow
from app.db.models.ocr import Job, OcrRequest, WebhookDelivery, WorkerHeartbeat
from app.db.models.request_log import ApiRequestLog
from tests.integration.helpers import BOOTSTRAP_TOKEN, auth_headers, submit_ocr

API = "/api/v1"


def _bootstrap(client: TestClient) -> str:
    resp = client.post(
        f"{API}/admin/auth/bootstrap",
        json={
            "email": "admin@example.com",
            "password": "password-12345",
            "bootstrap_token": BOOTSTRAP_TOKEN,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]["csrfToken"]


def _create_app(client: TestClient, csrf: str, name: str) -> tuple[str, str]:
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


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def _insert_logs(client: TestClient, rows: list[ApiRequestLog]) -> None:
    async def run() -> None:
        async with client.session_factory() as session:  # type: ignore[attr-defined]
            session.add_all(rows)
            await session.commit()

    _run(run())


def _log(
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


def test_overview_requires_admin_auth(client: TestClient) -> None:
    assert client.get(f"{API}/admin/overview").status_code == 401
    assert client.get(f"{API}/admin/overview/applications/{uuid4()}").status_code == 401


def test_default_window_empty_and_invalid_range(client: TestClient) -> None:
    _bootstrap(client)
    old_to = datetime(2020, 1, 2, tzinfo=UTC)
    old_from = datetime(2020, 1, 1, tzinfo=UTC)
    resp = client.get(
        f"{API}/admin/overview",
        params={"from": old_from.isoformat(), "to": old_to.isoformat()},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["service"] == "ocr-gateway-service"
    assert data["totals"] == {
        "requests": 0,
        "server_errors": 0,
        "rate_limited": 0,
        "error_rate": 0.0,
        "avg_latency_ms": None,
        "p95_latency_ms": None,
    }
    assert data["by_application"] == []
    assert data["by_application_total"] == 0
    assert data["details"] == {
        "jobs": {"queued": 0, "processing": 0, "completed": 0, "failed": 0},
        "webhooks": {"pending": 0, "failed": 0, "dead": 0},
        "workers_online": 0,
        "ocr_requests": 0,
        "failed_requests": 0,
    }

    default = client.get(f"{API}/admin/overview")
    assert default.status_code == 200
    period = default.json()["data"]["period"]
    start = datetime.fromisoformat(period["from"])
    end = datetime.fromisoformat(period["to"])
    assert timedelta(hours=23, minutes=59) < end - start <= timedelta(hours=24)

    equal = client.get(
        f"{API}/admin/overview",
        params={"from": "2027-01-01T00:00:00Z", "to": "2027-01-01T00:00:00Z"},
    )
    assert equal.status_code == 422
    assert equal.json()["data"]["errors"][0]["code"] == "VALIDATION_ERROR"

    reversed_range = client.get(
        f"{API}/admin/overview",
        params={"from": "2027-01-02T00:00:00Z", "to": "2027-01-01T00:00:00Z"},
    )
    assert reversed_range.status_code == 422
    assert client.get(f"{API}/admin/overview", params={"limit": 0}).status_code == 422
    assert client.get(f"{API}/admin/overview", params={"limit": 101}).status_code == 422


def test_window_filtering_and_metric_math(client: TestClient) -> None:
    _bootstrap(client)
    app_id, _ = _create_app(client, client.cookies.get("ogs_csrf") or "", "Metrics App")
    inside = datetime(2021, 6, 1, 12, tzinfo=UTC)
    outside = datetime(2021, 5, 1, 12, tzinfo=UTC)
    _insert_logs(
        client,
        [
            _log(app_id=UUID(app_id), status=200, latency=100, created_at=inside),
            _log(app_id=UUID(app_id), status=500, latency=200, created_at=inside),
            _log(app_id=UUID(app_id), status=429, latency=300, created_at=inside),
            _log(app_id=UUID(app_id), status=503, latency=400, created_at=inside),
            _log(app_id=UUID(app_id), status=200, latency=9999, created_at=outside),
        ],
    )
    resp = client.get(
        f"{API}/admin/overview",
        params={
            "from": "2021-06-01T00:00:00Z",
            "to": "2021-06-02T00:00:00Z",
        },
    )
    assert resp.status_code == 200, resp.text
    totals = resp.json()["data"]["totals"]
    assert totals["requests"] == 4
    assert totals["server_errors"] == 2
    assert totals["rate_limited"] == 1
    assert totals["error_rate"] == 0.5
    assert totals["avg_latency_ms"] == 250.0
    assert 300.0 <= totals["p95_latency_ms"] <= 400.0


def test_application_grouping_sorting_limit_and_single_app(client: TestClient) -> None:
    csrf = _bootstrap(client)
    app_b, _ = _create_app(client, csrf, "Beta App")
    app_a, _ = _create_app(client, csrf, "Alpha App")
    app_c, _ = _create_app(client, csrf, "Gamma App")
    ts = datetime(2022, 1, 1, tzinfo=UTC)
    rows = [
        _log(app_id=UUID(app_b), status=200, latency=10, created_at=ts),
        _log(app_id=UUID(app_a), status=200, latency=20, created_at=ts),
        _log(app_id=UUID(app_a), status=500, latency=30, created_at=ts),
        _log(app_id=UUID(app_a), status=200, latency=40, created_at=ts),
        _log(app_id=UUID(app_c), status=429, latency=50, created_at=ts),
        _log(app_id=None, status=200, latency=60, created_at=ts),
    ]
    _insert_logs(client, rows)
    resp = client.get(
        f"{API}/admin/overview",
        params={"from": "2022-01-01T00:00:00Z", "to": "2022-01-02T00:00:00Z", "limit": 2},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["by_application_total"] == 3
    assert [row["name"] for row in data["by_application"]] == ["Alpha App", "Beta App"]
    first = data["by_application"][0]
    assert first["id"] == app_a
    assert first["slug"] == "alpha-app"
    assert first["requests"] == 3
    assert first["server_errors"] == 1
    assert first["error_rate"] == round(1 / 3, 4)
    assert first["ocr_requests"] == 0
    assert first["failed_requests"] == 0
    assert first["queued_jobs"] == 0
    assert first["processing_jobs"] == 0

    single = client.get(f"{API}/admin/overview/applications/{app_a}")
    assert single.status_code == 200, single.text
    body = single.json()["data"]
    assert body["service"] == "ocr-gateway-service"
    assert body["application"] == {"id": app_a, "name": "Alpha App", "slug": "alpha-app"}
    assert body["totals"]["requests"] == 0

    missing = client.get(f"{API}/admin/overview/applications/{uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["data"]["errors"][0]["code"] == "RESOURCE_NOT_FOUND"


def _insert_ocr_fixture(client: TestClient, app_a: UUID, app_b: UUID) -> None:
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

    async def run() -> None:
        async with client.session_factory() as session:  # type: ignore[attr-defined]
            session.add_all(
                [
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
            )
            await session.commit()

    _run(run())


def test_ocr_job_webhook_worker_details_and_per_app_extras(client: TestClient) -> None:
    csrf = _bootstrap(client)
    app_a, _ = _create_app(client, csrf, "Alpha App")
    app_b, _ = _create_app(client, csrf, "Beta App")
    _insert_ocr_fixture(client, UUID(app_a), UUID(app_b))
    now = utcnow()
    _insert_logs(
        client,
        [
            _log(app_id=UUID(app_a), status=200, latency=10, created_at=now),
            _log(app_id=UUID(app_a), status=500, latency=20, created_at=now),
            _log(app_id=UUID(app_b), status=200, latency=30, created_at=now),
        ],
    )
    window = {
        "from": (now - timedelta(minutes=30)).isoformat(),
        "to": (now + timedelta(minutes=30)).isoformat(),
    }
    resp = client.get(f"{API}/admin/overview", params=window)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    details = data["details"]
    assert details["jobs"] == {"queued": 1, "processing": 1, "completed": 1, "failed": 2}
    assert details["webhooks"] == {"pending": 2, "failed": 1, "dead": 1}
    assert details["workers_online"] == 1
    assert details["ocr_requests"] == 3
    assert details["failed_requests"] == 1

    rows = {row["id"]: row for row in data["by_application"]}
    row_a = rows[app_a]
    assert row_a["requests"] == 2
    assert row_a["ocr_requests"] == 2
    assert row_a["failed_requests"] == 1
    assert row_a["queued_jobs"] == 1
    assert row_a["processing_jobs"] == 1
    row_b = rows[app_b]
    assert row_b["ocr_requests"] == 1
    assert row_b["failed_requests"] == 0
    assert row_b["queued_jobs"] == 0
    assert row_b["processing_jobs"] == 0

    single = client.get(f"{API}/admin/overview/applications/{app_a}", params=window)
    assert single.status_code == 200, single.text
    app_data = single.json()["data"]
    assert app_data["totals"]["requests"] == 2
    assert app_data["details"] == {
        "jobs": {"queued": 1, "processing": 1, "completed": 1, "failed": 2},
        "webhooks": {"pending": 1, "failed": 1, "dead": 1},
        "workers_online": 1,
        "ocr_requests": 2,
        "failed_requests": 1,
    }


def _captured_logs(client: TestClient) -> list[ApiRequestLog]:
    async def run() -> list[ApiRequestLog]:
        async with client.session_factory() as session:  # type: ignore[attr-defined]
            rows = await session.execute(select(ApiRequestLog).order_by(ApiRequestLog.created_at))
            return list(rows.scalars().all())

    return _run(run())


def test_middleware_records_app_id_and_skips_health(client: TestClient, monkeypatch: Any) -> None:
    csrf = _bootstrap(client)
    app_id, key = _create_app(client, csrf, "Capture App")
    resp = submit_ocr(client, key)
    assert resp.status_code == 201, resp.text
    request_id = resp.json()["data"]["id"]
    assert request_id
    health = client.get("/health", headers={"X-Request-ID": "health-ignored"})
    assert health.status_code == 200
    self_logs = client.get(
        f"{API}/ocr/requests/{uuid4()}",
        headers={**auth_headers(key), "X-Request-ID": "req-capture-1"},
    )
    assert self_logs.status_code == 404

    logs = _captured_logs(client)
    assert all(log.path != "/health" for log in logs)
    api_logs = [log for log in logs if log.path == f"{API}/ocr/requests"]
    assert len(api_logs) == 1
    assert api_logs[0].application_id == UUID(app_id)
    assert api_logs[0].status_code == 201
    trace_log = next(log for log in logs if log.request_id == "req-capture-1")
    assert trace_log.application_id == UUID(app_id)
    assert trace_log.status_code == 404


def test_middleware_records_rate_limited_and_server_errors(
    client: TestClient, monkeypatch: Any
) -> None:
    csrf = _bootstrap(client)
    app_id, _ = _create_app(client, csrf, "Limited App")
    csrf2 = client.cookies.get("ogs_csrf") or csrf
    key_resp = client.post(
        f"{API}/admin/applications/{app_id}/keys",
        json={"name": "limited", "rate_limit_per_minute": 1},
        headers={"X-CSRF-Token": csrf2},
    )
    limited_key = key_resp.json()["data"]["key"]
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    first = client.get(f"{API}/ocr/requests/{uuid4()}", headers=auth_headers(limited_key))
    assert first.status_code == 404
    second = client.get(f"{API}/ocr/requests/{uuid4()}", headers=auth_headers(limited_key))
    assert second.status_code == 429

    async def boom(*_: Any, **__: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr("app.modules.admin_apps.repository.list_applications", boom)
    with pytest.raises(RuntimeError):
        client.get(f"{API}/admin/applications", headers={"X-CSRF-Token": csrf2})

    logs = _captured_logs(client)
    limited_log = next(
        log
        for log in logs
        if log.status_code == 429 and log.path.startswith(f"{API}/ocr/requests/")
    )
    assert limited_log.application_id == UUID(app_id)
    server_log = next(log for log in logs if log.status_code == 500)
    assert server_log.path == f"{API}/admin/applications"
