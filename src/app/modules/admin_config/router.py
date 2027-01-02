from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import require_csrf
from app.db.models.runtime import RuntimeConfig
from app.db.session import get_db_session
from app.modules.admin_config.schemas import ConfigUpsert
from app.shared.envelope import envelope
from app.shared.pagination import PageParams, page_params, sort_spec

router = APIRouter(prefix="/admin/config", tags=["admin-config"])
Page = Annotated[PageParams, Depends(page_params)]


def _out(row: RuntimeConfig) -> dict[str, object]:
    return {
        "key": row.key,
        "value": row.value,
        "description": row.description,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.get("")
async def list_config(
    request: Request,
    page: Page,
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    conditions: list[Any] = []
    if page.search:
        needle = f"%{page.search}%"
        conditions.append(RuntimeConfig.key.ilike(needle) | RuntimeConfig.description.ilike(needle))
    total = await db.scalar(select(func.count()).select_from(RuntimeConfig).where(*conditions))
    sort_field, descending = sort_spec(
        page,
        default="key",
        allowed={"key", "updated_at"},
    )
    column = RuntimeConfig.key if sort_field == "key" else RuntimeConfig.updated_at
    rows = (
        (
            await db.execute(
                select(RuntimeConfig)
                .where(*conditions)
                .order_by(column.desc() if descending else column.asc())
                .offset(page.skip)
                .limit(page.limit)
            )
        )
        .scalars()
        .all()
    )
    return envelope(
        request,
        [_out(row) for row in rows],
        total=int(total or 0),
        skip=page.skip,
        limit=page.limit,
    )


@router.put("/{key}")
async def upsert_config(
    request: Request,
    key: str,
    payload: ConfigUpsert,
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    row = await db.get(RuntimeConfig, key)
    if row is None:
        row = RuntimeConfig(key=key, value=payload.value, description=payload.description)
        db.add(row)
    else:
        row.value = payload.value
        if payload.description is not None:
            row.description = payload.description
    await db.commit()
    await db.refresh(row)
    return envelope(request, _out(row))
