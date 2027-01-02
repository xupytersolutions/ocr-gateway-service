from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.constants import WEBHOOK_PROCESSING as PROCESSING
from app.core.security_utils import utcnow
from app.db.models.enums import WebhookDeliveryStatus
from app.db.models.ocr import WebhookDelivery


async def add_delivery(session: AsyncSession, delivery: WebhookDelivery) -> None:
    session.add(delivery)
    await session.flush()


async def get_by_event_id(session: AsyncSession, event_id: str) -> WebhookDelivery | None:
    stmt = select(WebhookDelivery).where(WebhookDelivery.event_id == event_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def claim_next_delivery(
    session: AsyncSession, worker_id: str, lease_seconds: int
) -> WebhookDelivery | None:
    now = utcnow()
    due = or_(
        WebhookDelivery.next_attempt_at.is_(None),
        WebhookDelivery.next_attempt_at <= now,
    )
    ready = and_(WebhookDelivery.status == WebhookDeliveryStatus.PENDING.value, due)
    expired = and_(
        WebhookDelivery.status == PROCESSING,
        WebhookDelivery.lease_expires_at.is_not(None),
        WebhookDelivery.lease_expires_at < now,
    )
    stmt = (
        select(WebhookDelivery)
        .where(or_(ready, expired))
        .order_by(WebhookDelivery.created_at)
        .limit(1)
    )
    if session.get_bind().dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)
    delivery = (await session.execute(stmt)).scalar_one_or_none()
    if delivery is None:
        return None
    delivery.status = PROCESSING
    delivery.attempts += 1
    delivery.lease_owner = worker_id
    delivery.lease_expires_at = now + timedelta(seconds=lease_seconds)
    delivery.next_attempt_at = None
    await session.commit()
    await session.refresh(delivery)
    return delivery


async def finalize_delivery(
    session: AsyncSession,
    *,
    delivery_id: UUID,
    worker_id: str,
    status: str,
    error: str | None,
    status_code: int | None,
    next_attempt_at: datetime | None,
    delivered: bool,
) -> bool:
    now = utcnow()
    values: dict[str, object] = {
        "status": status,
        "last_error": error,
        "last_status_code": status_code,
        "next_attempt_at": next_attempt_at,
        "lease_owner": None,
        "lease_expires_at": None,
    }
    if delivered:
        values["delivered_at"] = now
    stmt = (
        update(WebhookDelivery)
        .where(
            WebhookDelivery.id == delivery_id,
            WebhookDelivery.lease_owner == worker_id,
            WebhookDelivery.status == PROCESSING,
        )
        .values(**values)
        .returning(WebhookDelivery.id)
    )
    fenced = await session.execute(stmt)
    committed = fenced.scalar_one_or_none() is not None
    await session.commit()
    return committed
