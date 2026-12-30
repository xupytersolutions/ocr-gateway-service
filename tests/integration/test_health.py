# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
from __future__ import annotations

from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "ok"
    assert body["service"]
    assert isinstance(body["uptimeSeconds"], int)


def test_ready_degraded_without_worker(client: TestClient) -> None:
    response = client.get("/ready")
    body = response.json()
    assert response.status_code == 503
    assert body["status"] == "degraded"
    names = {check["name"] for check in body["checks"]}
    assert {"database", "worker"} == names


def test_root(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["apiPrefix"] == "/api/v1"
