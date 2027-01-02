# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import asyncio
from typing import Any

from fastapi.testclient import TestClient

from app.modules.webhooks.sender import WebhookResponse
from tests.integration.helpers import run_job_once, submit_ocr


def allow_public_url(url: str, *, allow_http: bool) -> str:
    return url


def zero_backoff(attempt: int, *, base_seconds: float, cap_seconds: float) -> float:
    return 0.0


async def load_deliveries(factory: Any) -> list[dict[str, Any]]:
    from sqlalchemy import select

    from app.db.models.ocr import WebhookDelivery

    async with factory() as session:
        rows = (await session.execute(select(WebhookDelivery))).scalars().all()
        return [
            {column.name: getattr(row, column.name) for column in row.__table__.columns}
            for row in rows
        ]


def deliveries(factory: Any) -> list[dict[str, Any]]:
    return asyncio.run(load_deliveries(factory))


class FakeSender:
    def __init__(self, response: WebhookResponse) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, **kwargs: Any) -> WebhookResponse:
        self.calls.append(kwargs)
        return self.response


def complete_job(client: TestClient, key: str, webhook_url: str) -> str:
    resp = submit_ocr(client, key, webhook_url=webhook_url)
    assert resp.status_code == 201, resp.text
    request_id = resp.json()["data"]["id"]
    run_job_once(client.session_factory)  # type: ignore[attr-defined]
    return request_id
