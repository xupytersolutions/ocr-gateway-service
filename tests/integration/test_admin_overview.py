# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from tests.integration.helpers import bootstrap
from tests.integration.overview_fixtures import (
    API,
    create_app_with_key,
    insert_logs,
    make_log,
)


def test_overview_requires_admin_auth(client: TestClient) -> None:
    assert client.get(f"{API}/admin/overview").status_code == 401
    assert client.get(f"{API}/admin/overview/applications/{uuid4()}").status_code == 401


def test_default_window_empty_and_invalid_range(client: TestClient) -> None:
    bootstrap(client)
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
    bootstrap(client)
    app_id, _ = create_app_with_key(client, client.cookies.get("ogs_csrf") or "", "Metrics App")
    inside = datetime(2021, 6, 1, 12, tzinfo=UTC)
    outside = datetime(2021, 5, 1, 12, tzinfo=UTC)
    insert_logs(
        client,
        [
            make_log(app_id=UUID(app_id), status=200, latency=100, created_at=inside),
            make_log(app_id=UUID(app_id), status=500, latency=200, created_at=inside),
            make_log(app_id=UUID(app_id), status=429, latency=300, created_at=inside),
            make_log(app_id=UUID(app_id), status=503, latency=400, created_at=inside),
            make_log(app_id=UUID(app_id), status=200, latency=9999, created_at=outside),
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
    csrf = bootstrap(client)
    app_b, _ = create_app_with_key(client, csrf, "Beta App")
    app_a, _ = create_app_with_key(client, csrf, "Alpha App")
    app_c, _ = create_app_with_key(client, csrf, "Gamma App")
    ts = datetime(2022, 1, 1, tzinfo=UTC)
    rows = [
        make_log(app_id=UUID(app_b), status=200, latency=10, created_at=ts),
        make_log(app_id=UUID(app_a), status=200, latency=20, created_at=ts),
        make_log(app_id=UUID(app_a), status=500, latency=30, created_at=ts),
        make_log(app_id=UUID(app_a), status=200, latency=40, created_at=ts),
        make_log(app_id=UUID(app_c), status=429, latency=50, created_at=ts),
        make_log(app_id=None, status=200, latency=60, created_at=ts),
    ]
    insert_logs(client, rows)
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
