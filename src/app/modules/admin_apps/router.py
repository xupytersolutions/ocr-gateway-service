from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import require_csrf
from app.core.errors import NotFoundError
from app.db.models.application import Application
from app.db.session import get_db_session
from app.modules.admin_apps import repository
from app.modules.admin_apps.schemas import ApplicationCreate, ApplicationUpdate
from app.shared.envelope import envelope
from app.shared.filters import parse_bool_filter
from app.shared.pagination import PageParams, page_params, sort_spec

router = APIRouter(prefix="/admin/applications", tags=["admin-applications"])
Page = Annotated[PageParams, Depends(page_params)]


def _out(app: Application) -> dict[str, object]:
    return {
        "id": str(app.id),
        "name": app.name,
        "is_active": app.is_active,
        "created_at": app.created_at.isoformat() if app.created_at else None,
    }


@router.get("")
async def list_applications(
    request: Request,
    page: Page,
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    is_active = parse_bool_filter(page.filters.get("is_active"), field="is_active")
    sort_field, descending = sort_spec(
        page,
        default="created_at",
        allowed={"created_at", "name", "is_active"},
        default_desc=True,
    )
    apps, total = await repository.list_applications(
        db,
        skip=page.skip,
        limit=page.limit,
        search=page.search,
        is_active=is_active,
        sort_field=sort_field,
        descending=descending,
    )
    return envelope(
        request,
        [_out(app) for app in apps],
        total=total,
        skip=page.skip,
        limit=page.limit,
    )


@router.post("", status_code=201)
async def create_application(
    request: Request,
    payload: ApplicationCreate,
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    app_obj = Application(name=payload.name.strip())
    db.add(app_obj)
    await db.commit()
    await db.refresh(app_obj)
    return envelope(request, _out(app_obj), status_code=201)


@router.patch("/{app_id}")
async def update_application(
    request: Request,
    app_id: UUID,
    payload: ApplicationUpdate,
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    app_obj = await db.get(Application, app_id)
    if app_obj is None:
        raise NotFoundError("Application not found")
    if payload.name is not None:
        app_obj.name = payload.name.strip()
    if payload.is_active is not None:
        app_obj.is_active = payload.is_active
    await db.commit()
    await db.refresh(app_obj)
    return envelope(request, _out(app_obj))
