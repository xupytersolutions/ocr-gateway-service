# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import asyncio
import base64
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.models.ocr import OcrRequest
from tests.integration.helpers import create_app_key, run_job_once, submit_ocr

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "golden"


def _request_rows(factory: Any) -> list[OcrRequest]:
    async def run() -> list[OcrRequest]:
        async with factory() as session:
            return list((await session.execute(select(OcrRequest))).scalars().all())

    return asyncio.run(run())


def test_same_idempotency_key_different_content_conflicts(client: TestClient) -> None:
    key = create_app_key(client)
    first = submit_ocr(client, key, idempotency_key="conflict-key")
    assert first.status_code == 201

    other_png = (FIXTURES / "invoice_borderless.png").read_bytes()
    second = client.post(
        "/api/v1/ocr/requests",
        json={
            "source_type": "base64",
            "content_base64": base64.b64encode(other_png).decode(),
            "filename": "other.png",
            "mode": "async",
            "idempotency_key": "conflict-key",
        },
        headers={"Authorization": f"Bearer {key}"},
    )
    assert second.status_code == 409
    assert second.json()["data"]["errors"][0]["code"] == "IDEMPOTENCY_CONFLICT"


def test_identical_concurrent_submissions_collapse_by_content_hash(
    client: TestClient,
) -> None:
    key = create_app_key(client)
    first = submit_ocr(client, key)
    assert first.status_code == 201
    first_id = first.json()["data"]["id"]

    second = submit_ocr(client, key)
    assert second.status_code == 201
    body = second.json()
    assert body["data"]["id"] == first_id
    assert body["data"]["deduped_by"] == "content_hash"

    rows = _request_rows(client.session_factory)  # type: ignore[attr-defined]
    assert len(rows) == 1


def test_completed_identical_submission_reuses_result(client: TestClient) -> None:
    key = create_app_key(client)
    first = submit_ocr(client, key)
    first_id = first.json()["data"]["id"]
    run_job_once(client.session_factory)  # type: ignore[attr-defined]

    second = submit_ocr(client, key)
    assert second.status_code == 201
    body = second.json()
    assert body["data"]["id"] == first_id
    assert body["data"]["status"] == "completed"
    assert body["data"]["deduped_by"] == "content_hash"
    assert len(_request_rows(client.session_factory)) == 1  # type: ignore[attr-defined]


def test_different_profile_does_not_dedupe(client: TestClient) -> None:
    key = create_app_key(client)
    first = submit_ocr(client, key)
    run_job_once(client.session_factory)  # type: ignore[attr-defined]

    second = submit_ocr(client, key, profile="none")
    assert second.status_code == 201
    assert second.json()["data"]["id"] != first.json()["data"]["id"]
    assert len(_request_rows(client.session_factory)) == 2  # type: ignore[attr-defined]


def test_language_hint_normalized_in_payload(client: TestClient) -> None:
    key = create_app_key(client)
    resp = submit_ocr(client, key, language_hint="ar")
    assert resp.status_code == 201

    rows = _request_rows(client.session_factory)  # type: ignore[attr-defined]
    assert len(rows) == 1
    assert (rows[0].payload or {})["language_hint"] == "arabic"


def test_unknown_language_hint_rejected(client: TestClient) -> None:
    key = create_app_key(client)
    resp = submit_ocr(client, key, language_hint="klingon")
    assert resp.status_code == 400
    assert resp.json()["data"]["errors"][0]["code"] == "UNSUPPORTED_LANGUAGE"
