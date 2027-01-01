# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false
from __future__ import annotations

import asyncio
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import settings

TINY_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwA"
    "EhQGAhKmMIQAAAABJRU5ErkJggg=="
)
TINY_PNG_BYTES = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c6300010000050001"
    "0d0a2db40000000049454e44ae426082"
)


def _bootstrap(client: TestClient) -> str:
    r = client.post(
        "/api/v1/admin/auth/bootstrap",
        json={
            "email": "admin@example.com",
            "password": "password-12345",
            "bootstrap_token": "test-bootstrap-token-123456",
        },
    )
    assert r.status_code == 201
    return r.json()["data"]["csrfToken"]


def _make_key(client: TestClient) -> str:
    csrf = _bootstrap(client)
    app = client.post(
        "/api/v1/admin/applications",
        json={"name": "billing"},
        headers={"X-CSRF-Token": csrf},
    )
    app_id = app.json()["data"]["id"]
    key_resp = client.post(
        f"/api/v1/admin/applications/{app_id}/keys",
        json={"name": "primary"},
        headers={"X-CSRF-Token": csrf},
    )
    assert key_resp.status_code == 201
    return key_resp.json()["data"]["key"]


def _run_processor_once(client: TestClient) -> None:
    from app.worker.processor import process_next_job

    factory = client.session_factory
    asyncio.run(process_next_job(factory, "test-worker"))


class _ProcessorThread:
    def __init__(self, client: TestClient) -> None:
        self._factory = client.session_factory
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        asyncio.run(self._loop())

    async def _loop(self) -> None:
        from app.worker.processor import process_next_job

        while not self._stop.is_set():
            did = await process_next_job(self._factory, "test-worker")
            if not did:
                await asyncio.sleep(0.05)

    def __enter__(self) -> _ProcessorThread:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join(timeout=5)


def test_async_submit_then_worker_completes(client: TestClient, tmp_path: Path) -> None:
    key = _make_key(client)
    resp = client.post(
        "/api/v1/ocr/requests",
        json={
            "source_type": "base64",
            "content_base64": TINY_PNG_B64,
            "filename": "tiny.png",
            "mode": "async",
        },
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 201
    body = resp.json()["data"]
    assert body["status"] == "queued"
    req_id = body["id"]
    temp_dir = Path(settings.ocr_temp_dir) / req_id
    assert temp_dir.exists()

    _run_processor_once(client)

    fetched = client.get(
        f"/api/v1/ocr/requests/{req_id}", headers={"Authorization": f"Bearer {key}"}
    )
    assert fetched.status_code == 200
    data = fetched.json()["data"]
    assert data["status"] == "completed"
    assert data["result"]["metadata"]["provider"] == "fake"
    assert "FAKE OCR TEXT" in data["result"]["text"]
    assert data["result"]["layout"]
    assert not temp_dir.exists()


def test_sync_submit_processes_end_to_end(client: TestClient) -> None:
    key = _make_key(client)
    with _ProcessorThread(client):
        resp = client.post(
            "/api/v1/ocr/requests",
            json={
                "source_type": "base64",
                "content_base64": TINY_PNG_B64,
                "filename": "tiny.png",
                "mode": "sync",
                "idempotency_key": "sync-1",
            },
            headers={"Authorization": f"Bearer {key}"},
        )
    assert resp.status_code == 201
    data = resp.json()["data"]
    assert data["status"] == "completed"
    assert "FAKE OCR TEXT" in data["result"]["text"]


def test_sync_timeout_without_webhook_is_typed_error(client: TestClient) -> None:
    key = _make_key(client)
    settings.sync_timeout_seconds = 0.3
    try:
        resp = client.post(
            "/api/v1/ocr/requests",
            json={
                "source_type": "base64",
                "content_base64": TINY_PNG_B64,
                "mode": "sync",
            },
            headers={"Authorization": f"Bearer {key}"},
        )
    finally:
        settings.sync_timeout_seconds = 10.0
    assert resp.status_code == 504
    assert resp.json()["data"]["errors"][0]["code"] == "OCR_TIMEOUT"


def test_sync_timeout_with_webhook_converts_to_async(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = _make_key(client)
    monkeypatch.setattr(settings, "sync_timeout_seconds", 0.3)
    resp = client.post(
        "/api/v1/ocr/requests",
        json={
            "source_type": "base64",
            "content_base64": TINY_PNG_B64,
            "mode": "sync",
            "webhook_url": "https://example.com/hook",
        },
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 201
    assert resp.json()["data"]["async_converted"] is True
    assert resp.json()["data"]["status"] == "queued"


def test_unsupported_format_rejected(client: TestClient) -> None:
    key = _make_key(client)
    resp = client.post(
        "/api/v1/ocr/requests",
        json={
            "source_type": "base64",
            "content_base64": "aGVsbG8gd29ybGQ=",
            "filename": "hello.txt",
            "mode": "async",
        },
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 400
    assert resp.json()["data"]["errors"][0]["code"] == "UNSUPPORTED_FORMAT"


def test_upload_endpoint(client: TestClient) -> None:
    key = _make_key(client)
    resp = client.post(
        "/api/v1/ocr/requests/upload",
        files={"file": ("tiny.png", TINY_PNG_BYTES, "image/png")},
        data={"mode": "async"},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert resp.status_code == 201
    assert resp.json()["data"]["status"] == "queued"
    _run_processor_once(client)
    fetched = client.get(
        f"/api/v1/ocr/requests/{resp.json()['data']['id']}",
        headers={"Authorization": f"Bearer {key}"},
    )
    assert fetched.json()["data"]["status"] == "completed"


def test_get_supports_response_format_projection(client: TestClient) -> None:
    key = _make_key(client)
    resp = client.post(
        "/api/v1/ocr/requests",
        json={
            "source_type": "base64",
            "content_base64": TINY_PNG_B64,
            "filename": "tiny.png",
            "mode": "async",
        },
        headers={"Authorization": f"Bearer {key}"},
    )
    req_id = resp.json()["data"]["id"]
    _run_processor_once(client)

    full = client.get(f"/api/v1/ocr/requests/{req_id}", headers={"Authorization": f"Bearer {key}"})
    assert full.json()["data"]["result"]["metadata"]["provider"] == "fake"

    text = client.get(
        f"/api/v1/ocr/requests/{req_id}?format=text",
        headers={"Authorization": f"Bearer {key}"},
    )
    assert text.status_code == 200
    tresult = text.json()["data"]["result"]
    assert tresult["format"] == "text"
    assert "FAKE OCR TEXT" in tresult["content"]
    assert "pages" not in tresult

    md = client.get(
        f"/api/v1/ocr/requests/{req_id}?format=markdown",
        headers={"Authorization": f"Bearer {key}"},
    )
    assert md.json()["data"]["result"]["format"] == "markdown"

    lines = client.get(
        f"/api/v1/ocr/requests/{req_id}?format=lines",
        headers={"Authorization": f"Bearer {key}"},
    )
    lresult = lines.json()["data"]["result"]
    assert lresult["format"] == "lines"
    assert isinstance(lresult["lines"], list)
    assert lresult["lines"][0]["text"]


def test_upload_accepts_response_format_text(client: TestClient) -> None:
    key = _make_key(client)
    with _ProcessorThread(client):
        resp = client.post(
            "/api/v1/ocr/requests/upload",
            files={"file": ("tiny.png", TINY_PNG_BYTES, "image/png")},
            data={"mode": "sync", "response_format": "text"},
            headers={"Authorization": f"Bearer {key}"},
        )
    assert resp.status_code == 201
    result = resp.json()["data"]["result"]
    assert result["format"] == "text"
    assert "content" in result
