from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import require_csrf
from app.core.errors import NotFoundError
from app.db.models.application import Application
from app.db.session import get_db_session
from app.modules.admin_apps.schemas import ApplicationCreate, ApplicationUpdate

router = APIRouter(prefix="/admin/applications", tags=["admin-applications"])


def _out(app: Application) -> dict[str, object]:
    return {"id": str(app.id), "name": app.name, "is_active": app.is_active}


@router.get("")
async def list_applications(
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    apps = (
        (await db.execute(select(Application).order_by(Application.created_at.desc())))
        .scalars()
        .all()
    )
    return {"data": [_out(a) for a in apps], "meta": {"count": len(apps)}}


@router.post("", status_code=201)
async def create_application(
    payload: ApplicationCreate,
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    app_obj = Application(name=payload.name.strip())
    db.add(app_obj)
    await db.commit()
    await db.refresh(app_obj)
    return {"data": _out(app_obj), "meta": {}}


@router.patch("/{app_id}")
async def update_application(
    app_id: UUID,
    payload: ApplicationUpdate,
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    app_obj = await db.get(Application, app_id)
    if app_obj is None:
        raise NotFoundError("Application not found")
    if payload.name is not None:
        app_obj.name = payload.name.strip()
    if payload.is_active is not None:
        app_obj.is_active = payload.is_active
    await db.commit()
    await db.refresh(app_obj)
    return {"data": _out(app_obj), "meta": {}}
