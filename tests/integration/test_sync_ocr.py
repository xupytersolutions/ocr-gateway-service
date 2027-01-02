# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from tests.integration.helpers import auth_headers, create_app_key, submit_ocr
from tests.integration.sync_ocr_helpers import ProcessorThread, run_processor_once


def test_async_submit_then_worker_completes(client: TestClient, tmp_path: Path) -> None:
    key = create_app_key(client)
    resp = submit_ocr(client, key)
    assert resp.status_code == 201
    body = resp.json()["data"]
    assert body["status"] == "queued"
    req_id = body["id"]
    temp_dir = Path(settings.ocr_temp_dir) / req_id
    assert temp_dir.exists()

    run_processor_once(client)

    fetched = client.get(f"/api/v1/ocr/requests/{req_id}", headers=auth_headers(key))
    assert fetched.status_code == 200
    data = fetched.json()["data"]
    assert data["status"] == "completed"
    assert data["result"]["metadata"]["provider"] == "fake"
    assert "FAKE OCR TEXT" in data["result"]["text"]
    assert data["result"]["layout"]
    assert not temp_dir.exists()


def test_sync_submit_processes_end_to_end(client: TestClient) -> None:
    key = create_app_key(client)
    with ProcessorThread(client):
        resp = submit_ocr(client, key, mode="sync", idempotency_key="sync-1")
    assert resp.status_code == 201
    data = resp.json()["data"]
    assert data["status"] == "completed"
    assert "FAKE OCR TEXT" in data["result"]["text"]


def test_sync_timeout_without_webhook_is_typed_error(client: TestClient) -> None:
    key = create_app_key(client)
    settings.sync_timeout_seconds = 0.3
    try:
        resp = submit_ocr(client, key, mode="sync")
    finally:
        settings.sync_timeout_seconds = 10.0
    assert resp.status_code == 504
    assert resp.json()["data"]["errors"][0]["code"] == "OCR_TIMEOUT"


def test_sync_timeout_with_webhook_converts_to_async(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = create_app_key(client)
    monkeypatch.setattr(settings, "sync_timeout_seconds", 0.3)
    resp = submit_ocr(
        client,
        key,
        mode="sync",
        webhook_url="https://example.com/hook",
    )
    assert resp.status_code == 201
    assert resp.json()["data"]["async_converted"] is True
    assert resp.json()["data"]["status"] == "queued"


def test_unsupported_format_rejected(client: TestClient) -> None:
    key = create_app_key(client)
    resp = submit_ocr(
        client,
        key,
        content_base64="aGVsbG8gd29ybGQ=",
        filename="hello.txt",
    )
    assert resp.status_code == 400
    assert resp.json()["data"]["errors"][0]["code"] == "UNSUPPORTED_FORMAT"
