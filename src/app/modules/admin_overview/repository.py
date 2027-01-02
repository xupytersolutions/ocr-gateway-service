from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.application import Application
from app.db.models.request_log import ApiRequestLog
from app.modules.admin_overview.repository_metrics import (
    postgres_app_metrics,
    postgres_core,
    sample_app_metrics,
    sample_core,
)


def _conditions(start: datetime, end: datetime, application_id: UUID | None = None) -> list[Any]:
    items: list[Any] = [
        ApiRequestLog.created_at >= start,
        ApiRequestLog.created_at <= end,
    ]
    if application_id is not None:
        items.append(ApiRequestLog.application_id == application_id)
    return items


def _is_postgres(session: AsyncSession) -> bool:
    return session.get_bind().dialect.name == "postgresql"


async def get_core_metrics(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    application_id: UUID | None = None,
) -> dict[str, object]:
    conditions = _conditions(start, end, application_id)
    if _is_postgres(session):
        return await postgres_core(session, conditions)
    return await sample_core(session, conditions)


async def get_app_metrics(
    session: AsyncSession, start: datetime, end: datetime
) -> dict[UUID, dict[str, object]]:
    conditions = _conditions(start, end)
    conditions.append(ApiRequestLog.application_id.is_not(None))
    if _is_postgres(session):
        return await postgres_app_metrics(session, conditions)
    return await sample_app_metrics(session, conditions)


async def get_applications(session: AsyncSession, ids: list[UUID]) -> dict[UUID, Application]:
    if not ids:
        return {}
    rows = (
        (await session.execute(select(Application).where(Application.id.in_(ids)))).scalars().all()
    )
    return {app.id: app for app in rows}
