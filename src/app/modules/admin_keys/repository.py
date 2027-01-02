from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.application import ApiKey


async def list_keys(
    session: AsyncSession,
    application_id: UUID,
    *,
    skip: int,
    limit: int,
    search: str | None,
    is_active: bool | None,
    sort_field: str,
    descending: bool,
) -> tuple[list[ApiKey], int]:
    conditions = [ApiKey.application_id == application_id]
    if search:
        needle = f"%{search}%"
        conditions.append((ApiKey.name.ilike(needle)) | (ApiKey.key_prefix.ilike(needle)))
    if is_active is not None:
        conditions.append(ApiKey.is_active.is_(is_active))

    total = await session.scalar(select(func.count()).select_from(ApiKey).where(*conditions))
    column = {
        "name": ApiKey.name,
        "created_at": ApiKey.created_at,
        "last_used_at": ApiKey.last_used_at,
    }.get(sort_field, ApiKey.created_at)
    ordering = column.desc() if descending else column.asc()
    rows = (
        (
            await session.execute(
                select(ApiKey).where(*conditions).order_by(ordering).offset(skip).limit(limit)
            )
        )
        .scalars()
        .all()
    )
    return list(rows), int(total or 0)
