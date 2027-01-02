from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_admin
from app.db.session import get_db_session
from app.modules.admin_overview import service
from app.shared.envelope import envelope

router = APIRouter(prefix="/admin/overview", tags=["admin-overview"])


@router.get("")
async def service_overview(
    request: Request,
    _: Annotated[object, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    from_at: Annotated[datetime | None, Query(alias="from")] = None,
    to_at: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Response:
    start, end = service.resolve_period(from_at, to_at)
    data = await service.build_service_overview(db, start, end, limit)
    return envelope(request, data)


@router.get("/applications/{application_id}")
async def application_overview(
    request: Request,
    application_id: UUID,
    _: Annotated[object, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    from_at: Annotated[datetime | None, Query(alias="from")] = None,
    to_at: Annotated[datetime | None, Query(alias="to")] = None,
) -> Response:
    start, end = service.resolve_period(from_at, to_at)
    data = await service.build_application_overview(db, application_id, start, end)
    return envelope(request, data)
