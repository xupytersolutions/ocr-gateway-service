# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

from uuid import UUID

from fastapi.testclient import TestClient

from app.modules.ocr_requests import completion
from tests.integration.helpers import create_app_key, run_job_once, submit_ocr
from tests.integration.queue_fixtures import claim, complete, expire_lease, reclaim, run, state


def test_expired_lease_is_reclaimed_and_processed_by_new_worker(
    client: TestClient,
) -> None:
    key = create_app_key(client)
    resp = submit_ocr(client, key)
    request_id = resp.json()["data"]["id"]

    job_id = run(claim(client.session_factory, "worker-A"))  # type: ignore[attr-defined]
    assert job_id is not None
    run(expire_lease(client.session_factory, job_id))  # type: ignore[attr-defined]

    assert run(reclaim(client.session_factory)) == 1  # type: ignore[attr-defined]
    reclaimed_id = run(claim(client.session_factory, "worker-B"))  # type: ignore[attr-defined]
    assert reclaimed_id == job_id

    outcome = run(
        complete(client.session_factory, job_id, UUID(request_id), "worker-B")  # type: ignore[attr-defined]
    )
    assert outcome == completion.OUTCOME_COMPLETED

    job_count, status, _ = run(state(client.session_factory, request_id))  # type: ignore[attr-defined]
    assert job_count == 1
    assert status == "completed"


def test_stale_worker_completion_is_fenced_and_webhook_enqueued_once(
    client: TestClient,
) -> None:
    key = create_app_key(client)
    resp = submit_ocr(client, key, webhook_url="https://hooks.example.com/ocr")
    request_id = resp.json()["data"]["id"]

    job_id = run(claim(client.session_factory, "worker-A"))  # type: ignore[attr-defined]
    assert job_id is not None
    run(expire_lease(client.session_factory, job_id))  # type: ignore[attr-defined]
    run(reclaim(client.session_factory))  # type: ignore[attr-defined]
    assert run(claim(client.session_factory, "worker-B")) == job_id  # type: ignore[attr-defined]

    stale = run(
        complete(client.session_factory, job_id, UUID(request_id), "worker-A")  # type: ignore[attr-defined]
    )
    assert stale == completion.OUTCOME_LOST

    fresh = run(
        complete(client.session_factory, job_id, UUID(request_id), "worker-B")  # type: ignore[attr-defined]
    )
    assert fresh == completion.OUTCOME_COMPLETED

    job_count, status, delivery_count = run(
        state(client.session_factory, request_id)  # type: ignore[attr-defined]
    )
    assert (job_count, status, delivery_count) == (1, "completed", 1)


def test_crashed_claimed_job_is_reclaimed_then_processor_completes_once(
    client: TestClient,
) -> None:
    key = create_app_key(client)
    resp = submit_ocr(client, key, webhook_url="https://hooks.example.com/ocr")
    request_id = resp.json()["data"]["id"]

    job_id = run(claim(client.session_factory, "crashed-worker"))  # type: ignore[attr-defined]
    assert job_id is not None
    run(expire_lease(client.session_factory, job_id))  # type: ignore[attr-defined]
    assert run(reclaim(client.session_factory)) == 1  # type: ignore[attr-defined]

    run_job_once(client.session_factory)  # type: ignore[attr-defined]

    job_count, status, delivery_count = run(
        state(client.session_factory, request_id)  # type: ignore[attr-defined]
    )
    assert job_count == 1
    assert status == "completed"
    assert delivery_count == 1
