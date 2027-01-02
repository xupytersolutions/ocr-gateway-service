from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.core.app_logging import get_logger
from app.core.backoff import jittered_backoff
from app.core.security_utils import utcnow
from app.core.ssrf import UnsafeUrlError, UrlResolutionError, validate_public_http_url
from app.db.models.enums import WebhookDeliveryStatus
from app.db.models.ocr import WebhookDelivery
from app.modules.webhooks import repository
from app.modules.webhooks.payload import build_event_envelope, event_id_for
from app.modules.webhooks.sender import WebhookResponse, post_webhook

logger = get_logger("app.webhooks")

SessionFactory = async_sessionmaker[AsyncSession]

_RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}


def build_terminal_delivery(
    *,
    request_id: UUID,
    job_id: UUID,
    webhook_url: str,
    event_type: str,
    data: dict[str, object],
) -> WebhookDelivery:
    now = utcnow()
    envelope = build_event_envelope(
        request_id=request_id, event_type=event_type, data=data, created_at=now
    )
    return WebhookDelivery(
        event_id=event_id_for(request_id),
        event_type=event_type,
        job_id=job_id,
        url=webhook_url,
        payload=envelope,
        status=WebhookDeliveryStatus.PENDING.value,
        attempts=0,
        max_attempts=settings.webhook_max_attempts,
        next_attempt_at=now,
    )


def _retryable(status_code: int | None) -> bool:
    return status_code is None or status_code in _RETRYABLE_STATUS


def _delivery_outcome(
    response: WebhookResponse, delivery: WebhookDelivery, now: datetime
) -> tuple[str, datetime | None, str | None, bool]:
    attempts = delivery.attempts
    max_attempts = delivery.max_attempts
    if response.status_code is not None and 200 <= response.status_code < 300:
        return WebhookDeliveryStatus.DELIVERED.value, None, None, True
    if response.status_code == 410 or not _retryable(response.status_code):
        return WebhookDeliveryStatus.DEAD.value, None, response.error, False
    if attempts < max_attempts:
        delay = jittered_backoff(
            attempts,
            base_seconds=settings.webhook_retry_base_seconds,
            cap_seconds=settings.webhook_retry_cap_seconds,
        )
        next_attempt_at = now + timedelta(seconds=delay)
        return WebhookDeliveryStatus.PENDING.value, next_attempt_at, response.error, False
    return WebhookDeliveryStatus.DEAD.value, None, response.error or "max attempts exhausted", False


async def process_next_delivery(session_factory: SessionFactory, worker_id: str) -> bool:
    async with session_factory() as session:
        delivery = await repository.claim_next_delivery(
            session, worker_id, settings.webhook_lease_seconds
        )
    if delivery is None:
        return False

    delivery_id = delivery.id
    blocked_reason: str | None = None
    resolution_error: str | None = None
    try:
        await asyncio.to_thread(
            validate_public_http_url, delivery.url, allow_http=settings.url_allow_http
        )
    except UnsafeUrlError as exc:
        blocked_reason = exc.message
    except UrlResolutionError as exc:
        resolution_error = exc.message

    if blocked_reason is not None:
        logger.warning(
            "webhook blocked by URL policy",
            extra={"extra_fields": {"delivery_id": str(delivery_id)}},
        )
        async with session_factory() as session:
            await repository.finalize_delivery(
                session,
                delivery_id=delivery_id,
                worker_id=worker_id,
                status=WebhookDeliveryStatus.DEAD.value,
                error=f"Blocked webhook URL: {blocked_reason}",
                status_code=None,
                next_attempt_at=None,
                delivered=False,
            )
        return True

    if resolution_error is not None:
        response = WebhookResponse(None, f"URL resolution failed: {resolution_error}")
    else:
        response = await post_webhook(
            url=delivery.url,
            secret=settings.webhook_signing_secret,
            delivery_id=str(delivery_id),
            event_id=delivery.event_id,
            event_type=delivery.event_type,
            payload=delivery.payload or {},
        )

    now = utcnow()
    status, next_attempt_at, error, delivered = _delivery_outcome(response, delivery, now)

    async with session_factory() as session:
        committed = await repository.finalize_delivery(
            session,
            delivery_id=delivery_id,
            worker_id=worker_id,
            status=status,
            error=error,
            status_code=response.status_code,
            next_attempt_at=next_attempt_at,
            delivered=delivered,
        )
    if not committed:
        logger.warning(
            "webhook finalize lost lease fence",
            extra={"extra_fields": {"delivery_id": str(delivery_id)}},
        )
    return True
