# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import asyncio
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.modules.webhooks import service as webhook_service
from app.modules.webhooks.sender import WebhookResponse
from app.modules.webhooks.signing import verify_signature
from tests.integration.helpers import (
    WEBHOOK_SECRET,
    create_app_key,
    run_delivery_once,
    run_job_once,
    submit_ocr,
)


def _allow_public_url(url: str, *, allow_http: bool) -> str:
    return url


def _zero_backoff(attempt: int, *, base_seconds: float, cap_seconds: float) -> float:
    return 0.0


def _deliveries(factory: Any) -> list[dict[str, Any]]:
    async def run() -> list[dict[str, Any]]:
        from sqlalchemy import select

        from app.db.models.ocr import WebhookDelivery

        async with factory() as session:
            rows = (await session.execute(select(WebhookDelivery))).scalars().all()
            return [
                {column.name: getattr(row, column.name) for column in row.__table__.columns}
                for row in rows
            ]

    return asyncio.run(run())


class _FakeSender:
    def __init__(self, response: WebhookResponse) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, **kwargs: Any) -> WebhookResponse:
        self.calls.append(kwargs)
        return self.response


def _complete_job(client: TestClient, key: str, webhook_url: str) -> str:
    resp = submit_ocr(client, key, webhook_url=webhook_url)
    assert resp.status_code == 201, resp.text
    request_id = resp.json()["data"]["id"]
    run_job_once(client.session_factory)  # type: ignore[attr-defined]
    return request_id


def test_completed_job_enqueues_signed_event_and_delivers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(webhook_service, "validate_public_http_url", _allow_public_url)
    key = create_app_key(client)
    sender = _FakeSender(WebhookResponse(200, None))
    monkeypatch.setattr(webhook_service, "post_webhook", sender)

    request_id = _complete_job(client, key, "https://hooks.example.com/ocr")

    deliveries = _deliveries(client.session_factory)  # type: ignore[attr-defined]
    assert len(deliveries) == 1
    delivery = deliveries[0]
    assert delivery["event_id"] == f"evt_{request_id.replace('-', '')}"
    assert delivery["event_type"] == "ocr.request.completed"
    assert delivery["status"] == "pending"
    assert delivery["payload"]["id"] == delivery["event_id"]
    assert delivery["payload"]["data"]["id"] == request_id

    assert run_delivery_once(client.session_factory) is True  # type: ignore[attr-defined]

    assert len(sender.calls) == 1
    call = sender.calls[0]
    assert call["event_type"] == "ocr.request.completed"
    assert call["event_id"] == delivery["event_id"]
    assert call["secret"] == settings.webhook_signing_secret

    final = _deliveries(client.session_factory)[0]  # type: ignore[attr-defined]
    assert final["status"] == "delivered"
    assert final["attempts"] == 1
    assert final["last_status_code"] == 200
    assert final["delivered_at"] is not None


def test_retryable_failures_backoff_then_dead(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "webhook_max_attempts", 3)
    monkeypatch.setattr(webhook_service, "jittered_backoff", _zero_backoff)
    monkeypatch.setattr(webhook_service, "validate_public_http_url", _allow_public_url)
    sender = _FakeSender(WebhookResponse(503, "HTTP 503"))
    monkeypatch.setattr(webhook_service, "post_webhook", sender)

    key = create_app_key(client)
    _complete_job(client, key, "https://hooks.example.com/ocr")

    for _ in range(3):
        assert run_delivery_once(client.session_factory) is True  # type: ignore[attr-defined]

    final = _deliveries(client.session_factory)[0]  # type: ignore[attr-defined]
    assert final["status"] == "dead"
    assert final["attempts"] == 3
    assert final["last_status_code"] == 503
    assert len(sender.calls) == 3


def test_permanent_client_error_goes_dead_immediately(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(webhook_service, "validate_public_http_url", _allow_public_url)
    sender = _FakeSender(WebhookResponse(400, "HTTP 400"))
    monkeypatch.setattr(webhook_service, "post_webhook", sender)

    key = create_app_key(client)
    _complete_job(client, key, "https://hooks.example.com/ocr")
    run_delivery_once(client.session_factory)  # type: ignore[attr-defined]

    final = _deliveries(client.session_factory)[0]  # type: ignore[attr-defined]
    assert final["status"] == "dead"
    assert final["attempts"] == 1


def test_dns_resolution_failure_retries_then_dead(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.ssrf import UrlResolutionError

    monkeypatch.setattr(settings, "webhook_max_attempts", 2)
    monkeypatch.setattr(webhook_service, "jittered_backoff", _zero_backoff)

    def fail_resolution(*a: object, **k: object) -> str:
        raise UrlResolutionError()

    monkeypatch.setattr(webhook_service, "validate_public_http_url", fail_resolution)

    key = create_app_key(client)
    _complete_job(client, key, "https://missing-dns.example/hook")

    assert run_delivery_once(client.session_factory) is True  # type: ignore[attr-defined]
    first = _deliveries(client.session_factory)[0]  # type: ignore[attr-defined]
    assert first["status"] == "pending"
    assert first["attempts"] == 1
    assert "resolution failed" in (first["last_error"] or "")
    assert first["next_attempt_at"] is not None

    assert run_delivery_once(client.session_factory) is True  # type: ignore[attr-defined]
    final = _deliveries(client.session_factory)[0]  # type: ignore[attr-defined]
    assert final["status"] == "dead"
    assert final["attempts"] == 2


def test_ssrf_blocked_url_goes_dead_without_sender(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "url_allow_http", True)

    async def fail_sender(**kwargs: Any) -> WebhookResponse:
        raise AssertionError("sender must not be called for blocked URL")

    monkeypatch.setattr(webhook_service, "post_webhook", fail_sender)

    key = create_app_key(client)
    _complete_job(client, key, "http://127.0.0.1:9/hook")
    run_delivery_once(client.session_factory)  # type: ignore[attr-defined]

    final = _deliveries(client.session_factory)[0]  # type: ignore[attr-defined]
    assert final["status"] == "dead"
    assert "Blocked webhook URL" in (final["last_error"] or "")


class _Receiver(BaseHTTPRequestHandler):
    received: list[dict[str, Any]] = []

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        type(self).received.append(
            {"body": body, "headers": {k: v for k, v in self.headers.items()}}
        )
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, format: str, *args: Any) -> None:
        return


def test_real_http_delivery_signature_verifies(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "url_allow_http", True)
    monkeypatch.setattr(webhook_service, "validate_public_http_url", _allow_public_url)
    _Receiver.received = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Receiver)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        key = create_app_key(client)
        _complete_job(client, key, f"http://127.0.0.1:{port}/hook")
        run_delivery_once(client.session_factory)  # type: ignore[attr-defined]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert len(_Receiver.received) == 1
    received = _Receiver.received[0]
    headers = received["headers"]
    assert headers["X-Webhook-Event"] == "ocr.request.completed"
    assert verify_signature(
        secret=WEBHOOK_SECRET,
        timestamp=headers["X-Webhook-Timestamp"],
        signature=headers["X-Webhook-Signature"],
        body=received["body"],
        tolerance_seconds=settings.webhook_timestamp_tolerance_seconds,
    )
    final = _deliveries(client.session_factory)[0]  # type: ignore[attr-defined]
    assert final["status"] == "delivered"
