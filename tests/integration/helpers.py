# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
from __future__ import annotations

import asyncio
from typing import Any

from fastapi.testclient import TestClient

BOOTSTRAP_TOKEN = "test-bootstrap-token-123456"
WEBHOOK_SECRET = "test-webhook-signing-secret-0123456789"

TINY_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwA"
    "EhQGAhKmMIQAAAABJRU5ErkJggg=="
)
TINY_PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c6300010000050001"
    "0d0a2db40000000049454e44ae426082"
)


def bootstrap(client: TestClient) -> str:
    resp = client.post(
        "/api/v1/admin/auth/bootstrap",
        json={
            "email": "admin@example.com",
            "password": "password-12345",
            "bootstrap_token": BOOTSTRAP_TOKEN,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["meta"]["csrfToken"]


def create_app_key(client: TestClient, name: str = "billing") -> str:
    csrf = bootstrap(client)
    app = client.post(
        "/api/v1/admin/applications",
        json={"name": name},
        headers={"X-CSRF-Token": csrf},
    )
    assert app.status_code == 201, app.text
    app_id = app.json()["data"]["id"]
    key_resp = client.post(
        f"/api/v1/admin/applications/{app_id}/keys",
        json={"name": "primary"},
        headers={"X-CSRF-Token": csrf},
    )
    assert key_resp.status_code == 201, key_resp.text
    return key_resp.json()["data"]["key"]


def auth_headers(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def submit_ocr(client: TestClient, key: str, **overrides: Any) -> Any:
    body: dict[str, Any] = {
        "source_type": "base64",
        "content_base64": TINY_PNG_B64,
        "filename": "tiny.png",
        "mode": "async",
    }
    body.update(overrides)
    return client.post("/api/v1/ocr/requests", json=body, headers=auth_headers(key))


def run_job_once(factory: Any, worker_id: str = "test-worker") -> None:
    from app.worker.processor import process_next_job

    asyncio.run(process_next_job(factory, worker_id))


def run_delivery_once(factory: Any, worker_id: str = "test-worker") -> bool:
    from app.modules.webhooks.service import process_next_delivery

    return asyncio.run(process_next_delivery(factory, worker_id))
