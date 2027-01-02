# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import settings

BOOTSTRAP = {
    "email": "admin@example.com",
    "password": "password-12345",
    "bootstrap_token": "test-bootstrap-token-123456",
}


def _bootstrap(client: TestClient) -> str:
    response = client.post(f"{settings.api_prefix}/admin/auth/bootstrap", json=BOOTSTRAP)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["meta"]["requestId"]
    assert body["meta"]["correlationId"]
    return body["data"]["csrfToken"]


def test_trace_headers_and_health_contract(client: TestClient) -> None:
    root = client.get("/")
    assert root.status_code == 200
    assert root.json()["apiPrefix"] == settings.api_prefix

    health = client.get("/health", headers={"X-Request-ID": "req-health-1"})
    assert health.status_code == 200
    assert health.headers["X-Request-ID"] == "req-health-1"
    assert health.headers["X-Correlation-ID"] == "req-health-1"
    assert health.json()["status"] == "ok"

    ready = client.get("/ready")
    assert ready.status_code in {200, 503}
    assert "checks" in ready.json()


def test_error_envelope_contains_trace_meta_and_security_headers(
    client: TestClient,
) -> None:
    response = client.get(
        f"{settings.api_prefix}/ocr/requests/00000000-0000-0000-0000-000000000000",
        headers={"X-Request-ID": "req-err-1", "X-Correlation-ID": "corr-err-1"},
    )
    assert response.status_code == 401
    assert response.headers["X-Request-ID"] == "req-err-1"
    assert response.headers["X-Correlation-ID"] == "corr-err-1"
    assert response.headers["x-content-type-options"].lower() == "nosniff"
    body = response.json()
    assert body["data"]["errors"][0]["code"] == "UNAUTHORIZED"
    assert body["meta"] == {
        "requestId": "req-err-1",
        "correlationId": "corr-err-1",
    }

    missing = client.get(
        "/missing-route",
        headers={"X-Request-ID": "req-404", "X-Correlation-ID": "corr-404"},
    )
    assert missing.status_code == 404
    assert missing.json()["data"]["errors"][0]["code"] == "RESOURCE_NOT_FOUND"
    assert missing.json()["meta"] == {
        "requestId": "req-404",
        "correlationId": "corr-404",
    }


def test_csrf_rejects_untrusted_origin(client: TestClient) -> None:
    csrf = _bootstrap(client)
    response = client.post(
        f"{settings.api_prefix}/admin/applications",
        json={"name": "Evil Origin App"},
        headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert response.json()["data"]["errors"][0]["code"] == "CSRF_INVALID"


def test_application_list_pagination_search_filter_sort(client: TestClient) -> None:
    csrf = _bootstrap(client)
    headers = {"X-CSRF-Token": csrf}
    for name in ("Gamma", "Alpha", "Beta"):
        created = client.post(
            f"{settings.api_prefix}/admin/applications",
            json={"name": name},
            headers=headers,
        )
        assert created.status_code == 201, created.text

    first = client.get(
        f"{settings.api_prefix}/admin/applications",
        params={"page": 1, "size": 2, "filter": "is_active:true", "sort": "name"},
        headers=headers,
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["meta"]["total"] == 3
    assert body["meta"]["skip"] == 0
    assert body["meta"]["limit"] == 2
    assert [item["name"] for item in body["data"]] == ["Alpha", "Beta"]

    second = client.get(
        f"{settings.api_prefix}/admin/applications",
        params={"page": 2, "size": 2, "sort": "name"},
        headers=headers,
    )
    assert second.status_code == 200
    assert [item["name"] for item in second.json()["data"]] == ["Gamma"]

    searched = client.get(
        f"{settings.api_prefix}/admin/applications",
        params={"search": "amm", "sort": "-name"},
        headers=headers,
    )
    assert searched.status_code == 200
    assert [item["name"] for item in searched.json()["data"]] == ["Gamma"]


def test_api_key_list_pagination_and_search(client: TestClient) -> None:
    csrf = _bootstrap(client)
    headers = {"X-CSRF-Token": csrf}
    app = client.post(
        f"{settings.api_prefix}/admin/applications",
        json={"name": "Keys App"},
        headers=headers,
    )
    app_id = app.json()["data"]["id"]
    for name in ("key-alpha", "key-beta", "key-gamma"):
        created = client.post(
            f"{settings.api_prefix}/admin/applications/{app_id}/keys",
            json={"name": name},
            headers=headers,
        )
        assert created.status_code == 201, created.text

    first = client.get(
        f"{settings.api_prefix}/admin/applications/{app_id}/keys",
        params={"page": 1, "size": 2, "sort": "name"},
        headers=headers,
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["meta"]["total"] == 3
    assert body["meta"]["limit"] == 2
    assert [item["name"] for item in body["data"]] == ["key-alpha", "key-beta"]

    searched = client.get(
        f"{settings.api_prefix}/admin/applications/{app_id}/keys",
        params={"search": "gamma"},
        headers=headers,
    )
    assert searched.status_code == 200
    assert [item["name"] for item in searched.json()["data"]] == ["key-gamma"]


def test_config_list_pagination_and_search(client: TestClient) -> None:
    csrf = _bootstrap(client)
    headers = {"X-CSRF-Token": csrf}
    for key in ("contract.a", "contract.b"):
        saved = client.put(
            f"{settings.api_prefix}/admin/config/{key}",
            json={"value": {"enabled": True}, "description": "contract"},
            headers=headers,
        )
        assert saved.status_code == 200, saved.text

    response = client.get(
        f"{settings.api_prefix}/admin/config",
        params={"search": "contract", "size": 1},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["meta"]["total"] == 2
    assert body["meta"]["limit"] == 1
    assert len(body["data"]) == 1
