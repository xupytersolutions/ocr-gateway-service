# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
from __future__ import annotations

from fastapi.testclient import TestClient

BOOTSTRAP_TOKEN = "test-bootstrap-token-123456"


def _bootstrap(client: TestClient) -> str:
    r = client.post(
        "/api/v1/admin/auth/bootstrap",
        json={
            "email": "admin@example.com",
            "password": "password-12345",
            "bootstrap_token": BOOTSTRAP_TOKEN,
        },
    )
    assert r.status_code == 201
    return r.json()["meta"]["csrfToken"]


def _login(client: TestClient) -> str:
    r = client.post(
        "/api/v1/admin/auth/login",
        json={"email": "admin@example.com", "password": "password-12345"},
    )
    assert r.status_code == 200
    return r.json()["meta"]["csrfToken"]


def test_bootstrap_login_me_flow(client: TestClient) -> None:
    csrf = _bootstrap(client)
    me = client.get("/api/v1/admin/auth/me")
    assert me.status_code == 200
    assert me.json()["data"]["email"] == "admin@example.com"

    out = client.post("/api/v1/admin/auth/logout", headers={"X-CSRF-Token": csrf})
    assert out.status_code == 200

    me2 = client.get("/api/v1/admin/auth/me")
    assert me2.status_code == 401

    csrf2 = _login(client)
    assert csrf2


def test_bootstrap_rejected_twice(client: TestClient) -> None:
    _bootstrap(client)
    r = client.post(
        "/api/v1/admin/auth/bootstrap",
        json={
            "email": "other@example.com",
            "password": "password-12345",
            "bootstrap_token": BOOTSTRAP_TOKEN,
        },
    )
    assert r.status_code == 409


def test_csrf_required_for_admin_mutation(client: TestClient) -> None:
    _bootstrap(client)
    r = client.post("/api/v1/admin/applications", json={"name": "app-a"})
    assert r.status_code == 403


def test_app_key_and_authenticated_ocr_request(client: TestClient) -> None:
    csrf = _bootstrap(client)
    app = client.post(
        "/api/v1/admin/applications",
        json={"name": "billing"},
        headers={"X-CSRF-Token": csrf},
    )
    assert app.status_code == 201
    app_id = app.json()["data"]["id"]

    key_resp = client.post(
        f"/api/v1/admin/applications/{app_id}/keys",
        json={"name": "primary", "rate_limit_per_minute": 60},
        headers={"X-CSRF-Token": csrf},
    )
    assert key_resp.status_code == 201
    raw_key = key_resp.json()["data"]["key"]
    assert raw_key.startswith("ogk_")

    denied = client.post(
        "/api/v1/ocr/requests",
        json={"source_type": "base64", "content_base64": "aGVsbG8="},
    )
    assert denied.status_code == 401

    tiny_png = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwA"
        "EhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    ok = client.post(
        "/api/v1/ocr/requests",
        json={
            "source_type": "base64",
            "content_base64": tiny_png,
            "filename": "tiny.png",
            "idempotency_key": "idem-1",
            "mode": "async",
        },
        headers={"Authorization": f"Bearer {raw_key}"},
    )
    assert ok.status_code == 201
    body = ok.json()["data"]
    assert body["status"] == "queued"
    req_id = body["id"]

    again = client.post(
        "/api/v1/ocr/requests",
        json={
            "source_type": "base64",
            "content_base64": tiny_png,
            "filename": "tiny.png",
            "idempotency_key": "idem-1",
            "mode": "async",
        },
        headers={"Authorization": f"Bearer {raw_key}"},
    )
    assert again.status_code == 201
    assert again.json()["meta"]["idempotent"] is True
    assert again.json()["data"]["id"] == req_id

    fetched = client.get(
        f"/api/v1/ocr/requests/{req_id}",
        headers={"Authorization": f"Bearer {raw_key}"},
    )
    assert fetched.status_code == 200
    assert fetched.json()["data"]["id"] == req_id
