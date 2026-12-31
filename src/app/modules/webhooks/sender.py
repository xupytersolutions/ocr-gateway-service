from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from app.config import settings
from app.modules.webhooks.signing import serialize_payload, sign_payload


@dataclass(frozen=True)
class WebhookResponse:
    status_code: int | None
    error: str | None


def build_headers(
    *,
    delivery_id: str,
    event_id: str,
    event_type: str,
    timestamp: str,
    signature: str,
) -> dict[str, str]:
    return {
        "Content-Type": "application/json",
        "User-Agent": "ocr-gateway-service",
        "X-Webhook-Delivery": delivery_id,
        "X-Webhook-Event-Id": event_id,
        "X-Webhook-Event": event_type,
        "X-Webhook-Timestamp": timestamp,
        "X-Webhook-Signature": signature,
    }


async def post_webhook(
    *,
    url: str,
    secret: str,
    delivery_id: str,
    event_id: str,
    event_type: str,
    payload: dict[str, object],
) -> WebhookResponse:
    body = serialize_payload(payload)
    timestamp = str(int(time.time()))
    signature = sign_payload(secret, timestamp, body)
    headers = build_headers(
        delivery_id=delivery_id,
        event_id=event_id,
        event_type=event_type,
        timestamp=timestamp,
        signature=signature,
    )
    try:
        async with httpx.AsyncClient(timeout=settings.webhook_timeout_seconds) as client:
            response = await client.post(url, content=body, headers=headers)
    except httpx.TimeoutException as exc:
        return WebhookResponse(None, f"Request timed out: {exc}")
    except httpx.HTTPError as exc:
        return WebhookResponse(None, f"Request failed: {exc}")
    if 200 <= response.status_code < 300:
        return WebhookResponse(response.status_code, None)
    detail = response.text[:200].replace("\n", " ")
    return WebhookResponse(response.status_code, f"HTTP {response.status_code}: {detail}")
