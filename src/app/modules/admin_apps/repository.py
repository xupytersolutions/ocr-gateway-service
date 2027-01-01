from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.application import Application


async def list_applications(
    session: AsyncSession,
    *,
    skip: int,
    limit: int,
    search: str | None,
    is_active: bool | None,
    sort_field: str,
    descending: bool,
) -> tuple[list[Application], int]:
    conditions: list[Any] = []
    if search:
        conditions.append(Application.name.ilike(f"%{search}%"))
    if is_active is not None:
        conditions.append(Application.is_active.is_(is_active))

    total = await session.scalar(select(func.count()).select_from(Application).where(*conditions))
    column = {
        "name": Application.name,
        "is_active": Application.is_active,
        "created_at": Application.created_at,
    }.get(sort_field, Application.created_at)
    ordering = column.desc() if descending else column.asc()
    rows = (
        (
            await session.execute(
                select(Application).where(*conditions).order_by(ordering).offset(skip).limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total or 0)
