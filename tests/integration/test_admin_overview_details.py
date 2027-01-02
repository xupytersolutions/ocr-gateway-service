# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.core.time_utils import utcnow
from tests.integration.helpers import auth_headers, bootstrap, submit_ocr
from tests.integration.overview_fixtures import (
    API,
    captured_logs,
    create_app_with_key,
    insert_logs,
    insert_ocr_fixture,
    make_log,
)


def test_ocr_job_webhook_worker_details_and_per_app_extras(client: TestClient) -> None:
    csrf = bootstrap(client)
    app_a, _ = create_app_with_key(client, csrf, "Alpha App")
    app_b, _ = create_app_with_key(client, csrf, "Beta App")
    insert_ocr_fixture(client, UUID(app_a), UUID(app_b))
    now = utcnow()
    insert_logs(
        client,
        [
            make_log(app_id=UUID(app_a), status=200, latency=10, created_at=now),
            make_log(app_id=UUID(app_a), status=500, latency=20, created_at=now),
            make_log(app_id=UUID(app_b), status=200, latency=30, created_at=now),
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


def test_middleware_records_app_id_and_skips_health(client: TestClient, monkeypatch: Any) -> None:
    csrf = bootstrap(client)
    app_id, key = create_app_with_key(client, csrf, "Capture App")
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

    logs = captured_logs(client)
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
    csrf = bootstrap(client)
    app_id, _ = create_app_with_key(client, csrf, "Limited App")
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

    logs = captured_logs(client)
    limited_log = next(
        log
        for log in logs
        if log.status_code == 429 and log.path.startswith(f"{API}/ocr/requests/")
    )
    assert limited_log.application_id == UUID(app_id)
    server_log = next(log for log in logs if log.status_code == 500)
    assert server_log.path == f"{API}/admin/applications"
