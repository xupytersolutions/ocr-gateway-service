# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false
from __future__ import annotations

from fastapi.testclient import TestClient

from tests.integration.helpers import (
    TINY_PNG_BYTES,
    auth_headers,
    create_app_key,
    submit_ocr,
)
from tests.integration.sync_ocr_helpers import ProcessorThread, run_processor_once


def test_upload_endpoint(client: TestClient) -> None:
    key = create_app_key(client)
    resp = client.post(
        "/api/v1/ocr/requests/upload",
        files={"file": ("tiny.png", TINY_PNG_BYTES, "image/png")},
        data={"mode": "async"},
        headers=auth_headers(key),
    )
    assert resp.status_code == 201
    assert resp.json()["data"]["status"] == "queued"
    run_processor_once(client)
    fetched = client.get(
        f"/api/v1/ocr/requests/{resp.json()['data']['id']}",
        headers=auth_headers(key),
    )
    assert fetched.json()["data"]["status"] == "completed"


def test_get_supports_response_format_projection(client: TestClient) -> None:
    key = create_app_key(client)
    resp = submit_ocr(client, key)
    req_id = resp.json()["data"]["id"]
    run_processor_once(client)

    full = client.get(f"/api/v1/ocr/requests/{req_id}", headers=auth_headers(key))
    assert full.json()["data"]["result"]["metadata"]["provider"] == "fake"

    text = client.get(
        f"/api/v1/ocr/requests/{req_id}?format=text",
        headers=auth_headers(key),
    )
    assert text.status_code == 200
    tresult = text.json()["data"]["result"]
    assert tresult["format"] == "text"
    assert "FAKE OCR TEXT" in tresult["content"]
    assert "pages" not in tresult

    md = client.get(
        f"/api/v1/ocr/requests/{req_id}?format=markdown",
        headers=auth_headers(key),
    )
    assert md.json()["data"]["result"]["format"] == "markdown"

    lines = client.get(
        f"/api/v1/ocr/requests/{req_id}?format=lines",
        headers=auth_headers(key),
    )
    lresult = lines.json()["data"]["result"]
    assert lresult["format"] == "lines"
    assert isinstance(lresult["lines"], list)
    assert lresult["lines"][0]["text"]


def test_upload_accepts_response_format_text(client: TestClient) -> None:
    key = create_app_key(client)
    with ProcessorThread(client):
        resp = client.post(
            "/api/v1/ocr/requests/upload",
            files={"file": ("tiny.png", TINY_PNG_BYTES, "image/png")},
            data={"mode": "sync", "response_format": "text"},
            headers=auth_headers(key),
        )
    assert resp.status_code == 201
    result = resp.json()["data"]["result"]
    assert result["format"] == "text"
    assert "content" in result
