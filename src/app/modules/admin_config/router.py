from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import require_csrf
from app.db.models.runtime import RuntimeConfig
from app.db.session import get_db_session
from app.modules.admin_config.schemas import ConfigUpsert

router = APIRouter(prefix="/admin/config", tags=["admin-config"])


@router.get("")
async def list_config(
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    rows = (await db.execute(select(RuntimeConfig).order_by(RuntimeConfig.key))).scalars().all()
    return {
        "data": [{"key": r.key, "value": r.value, "description": r.description} for r in rows],
        "meta": {"count": len(rows)},
    }


@router.put("/{key}")
async def upsert_config(
    key: str,
    payload: ConfigUpsert,
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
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
    return {
        "data": {"key": row.key, "value": row.value, "description": row.description},
        "meta": {},
    }
