from __future__ import annotations

import math
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.constants import P95, RATE_LIMIT_STATUS, SERVER_ERROR_STATUS
from app.db.models.application import Application
from app.db.models.request_log import ApiRequestLog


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


def _p95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, math.ceil(P95 * len(ordered)) - 1)
    return float(ordered[index])


def public_metrics(
    requests: int,
    server_errors: int,
    rate_limited: int,
    avg_latency: float | None,
    p95_latency: float | None,
) -> dict[str, object]:
    error_rate = server_errors / requests if requests else 0.0
    return {
        "requests": int(requests),
        "server_errors": int(server_errors),
        "rate_limited": int(rate_limited),
        "error_rate": round(error_rate, 4),
        "avg_latency_ms": round(float(avg_latency), 2) if avg_latency is not None else None,
        "p95_latency_ms": round(float(p95_latency), 2) if p95_latency is not None else None,
    }


def _from_samples(samples: list[tuple[int, float]]) -> dict[str, object]:
    latencies = [float(latency) for _, latency in samples]
    server_errors = sum(1 for status, _ in samples if status >= SERVER_ERROR_STATUS)
    rate_limited = sum(1 for status, _ in samples if status == RATE_LIMIT_STATUS)
    avg = sum(latencies) / len(latencies) if latencies else None
    return public_metrics(len(samples), server_errors, rate_limited, avg, _p95(latencies))


async def _postgres_core(session: AsyncSession, conditions: list[Any]) -> dict[str, object]:
    p95_expr = func.percentile_cont(P95).within_group(ApiRequestLog.latency_ms)
    stmt = select(
        func.count(ApiRequestLog.id),
        func.coalesce(
            func.sum(case((ApiRequestLog.status_code >= SERVER_ERROR_STATUS, 1), else_=0)), 0
        ),
        func.coalesce(
            func.sum(case((ApiRequestLog.status_code == RATE_LIMIT_STATUS, 1), else_=0)), 0
        ),
        func.avg(ApiRequestLog.latency_ms),
        p95_expr,
    ).where(*conditions)
    row = (await session.execute(stmt)).one()
    return public_metrics(int(row[0]), int(row[1]), int(row[2]), row[3], row[4])


async def _sample_core(session: AsyncSession, conditions: list[Any]) -> dict[str, object]:
    stmt = select(ApiRequestLog.status_code, ApiRequestLog.latency_ms).where(*conditions)
    rows = (await session.execute(stmt)).all()
    return _from_samples([(int(row[0]), float(row[1])) for row in rows])


async def get_core_metrics(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    application_id: UUID | None = None,
) -> dict[str, object]:
    conditions = _conditions(start, end, application_id)
    if _is_postgres(session):
        return await _postgres_core(session, conditions)
    return await _sample_core(session, conditions)


def _group_samples(rows: list[Any]) -> dict[UUID, dict[str, object]]:
    grouped: dict[UUID, list[tuple[int, float]]] = {}
    for row in rows:
        app_id = row[0]
        grouped.setdefault(app_id, []).append((int(row[1]), float(row[2])))
    return {app_id: _from_samples(samples) for app_id, samples in grouped.items()}


async def _postgres_app_metrics(
    session: AsyncSession, conditions: list[Any]
) -> dict[UUID, dict[str, object]]:
    p95_expr = func.percentile_cont(P95).within_group(ApiRequestLog.latency_ms)
    stmt = (
        select(
            ApiRequestLog.application_id,
            func.count(ApiRequestLog.id),
            func.coalesce(
                func.sum(case((ApiRequestLog.status_code >= SERVER_ERROR_STATUS, 1), else_=0)),
                0,
            ),
            func.coalesce(
                func.sum(case((ApiRequestLog.status_code == RATE_LIMIT_STATUS, 1), else_=0)),
                0,
            ),
            func.avg(ApiRequestLog.latency_ms),
            p95_expr,
        )
        .where(*conditions)
        .group_by(ApiRequestLog.application_id)
    )
    rows = (await session.execute(stmt)).all()
    result: dict[UUID, dict[str, object]] = {}
    for row in rows:
        app_id = row[0]
        if app_id is None:
            continue
        result[app_id] = public_metrics(int(row[1]), int(row[2]), int(row[3]), row[4], row[5])
    return result


async def _sample_app_metrics(
    session: AsyncSession, conditions: list[Any]
) -> dict[UUID, dict[str, object]]:
    stmt = select(
        ApiRequestLog.application_id,
        ApiRequestLog.status_code,
        ApiRequestLog.latency_ms,
    ).where(*conditions)
    rows = (await session.execute(stmt)).all()
    return _group_samples([row for row in rows if row[0] is not None])


async def get_app_metrics(
    session: AsyncSession, start: datetime, end: datetime
) -> dict[UUID, dict[str, object]]:
    conditions = _conditions(start, end)
    conditions.append(ApiRequestLog.application_id.is_not(None))
    if _is_postgres(session):
        return await _postgres_app_metrics(session, conditions)
    return await _sample_app_metrics(session, conditions)


async def get_applications(session: AsyncSession, ids: list[UUID]) -> dict[UUID, Application]:
    if not ids:
        return {}
    rows = (
        (await session.execute(select(Application).where(Application.id.in_(ids)))).scalars().all()
    )
    return {app.id: app for app in rows}
