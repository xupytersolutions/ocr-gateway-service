from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import require_csrf
from app.core.errors import NotFoundError
from app.core.security_utils import generate_api_key
from app.core.time_utils import utcnow
from app.db.models.application import ApiKey, Application
from app.db.session import get_db_session
from app.modules.admin_keys import repository
from app.modules.admin_keys.schemas import ApiKeyCreate, ApiKeyUpdate
from app.shared.envelope import envelope
from app.shared.filters import parse_bool_filter
from app.shared.pagination import PageParams, page_params, sort_spec

router = APIRouter(prefix="/admin", tags=["admin-keys"])
Page = Annotated[PageParams, Depends(page_params)]


def _out(
    key: ApiKey,
    *,
    raw_key: str | None = None,
    rotated_from: UUID | None = None,
) -> dict[str, object]:
    data: dict[str, object] = {
        "id": str(key.id),
        "application_id": str(key.application_id),
        "name": key.name,
        "key_prefix": key.key_prefix,
        "is_active": key.is_active,
        "max_file_size_bytes": key.max_file_size_bytes,
        "max_pages": key.max_pages,
        "rate_limit_per_minute": key.rate_limit_per_minute,
        "usage_count": key.usage_count,
        "last_used_at": key.last_used_at.isoformat() if key.last_used_at else None,
        "revoked_at": key.revoked_at.isoformat() if key.revoked_at else None,
        "created_at": key.created_at.isoformat() if key.created_at else None,
    }
    if raw_key is not None:
        data["key"] = raw_key
    if rotated_from is not None:
        data["rotated_from_id"] = str(rotated_from)
    return data


async def _get_app(db: AsyncSession, app_id: UUID) -> Application:
    app = await db.get(Application, app_id)
    if app is None:
        raise NotFoundError("Application not found")
    return app


async def _get_key(db: AsyncSession, app_id: UUID, key_id: UUID) -> ApiKey:
    key = await db.get(ApiKey, key_id)
    if key is None or key.application_id != app_id:
        raise NotFoundError("API key not found")
    return key


@router.get("/applications/{app_id}/keys")
async def list_keys(
    request: Request,
    app_id: UUID,
    page: Page,
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    await _get_app(db, app_id)
    is_active = parse_bool_filter(page.filters.get("is_active"), field="is_active")
    sort_field, descending = sort_spec(
        page,
        default="created_at",
        allowed={"created_at", "name", "last_used_at"},
        default_desc=True,
    )
    keys, total = await repository.list_keys(
        db,
        app_id,
        skip=page.skip,
        limit=page.limit,
        search=page.search,
        is_active=is_active,
        sort_field=sort_field,
        descending=descending,
    )
    return envelope(
        request,
        [_out(key) for key in keys],
        total=total,
        skip=page.skip,
        limit=page.limit,
    )


@router.post("/applications/{app_id}/keys", status_code=201)
async def create_key(
    request: Request,
    app_id: UUID,
    payload: ApiKeyCreate,
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    await _get_app(db, app_id)
    raw, prefix, key_hash = generate_api_key()
    key = ApiKey(
        application_id=app_id,
        name=payload.name.strip(),
        key_prefix=prefix,
        key_hash=key_hash,
        max_file_size_bytes=payload.max_file_size_bytes,
        max_pages=payload.max_pages,
        rate_limit_per_minute=payload.rate_limit_per_minute,
    )
    db.add(key)
    await db.commit()
    await db.refresh(key)
    return envelope(request, _out(key, raw_key=raw), status_code=201)


@router.patch("/applications/{app_id}/keys/{key_id}")
async def update_key(
    request: Request,
    app_id: UUID,
    key_id: UUID,
    payload: ApiKeyUpdate,
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    key = await _get_key(db, app_id, key_id)
    if payload.name is not None:
        key.name = payload.name.strip()
    if payload.is_active is not None:
        key.is_active = payload.is_active
        if not payload.is_active:
            key.revoked_at = utcnow()
        else:
            key.revoked_at = None
    if payload.max_file_size_bytes is not None:
        key.max_file_size_bytes = payload.max_file_size_bytes
    if payload.max_pages is not None:
        key.max_pages = payload.max_pages
    if payload.rate_limit_per_minute is not None:
        key.rate_limit_per_minute = payload.rate_limit_per_minute
    await db.commit()
    await db.refresh(key)
    return envelope(request, _out(key))


@router.post("/applications/{app_id}/keys/{key_id}/rotate", status_code=201)
async def rotate_key(
    request: Request,
    app_id: UUID,
    key_id: UUID,
    _: Annotated[object, Depends(require_csrf)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    old = await _get_key(db, app_id, key_id)
    old.is_active = False
    old.revoked_at = utcnow()
    raw, prefix, key_hash = generate_api_key()
    new = ApiKey(
        application_id=app_id,
        name=old.name,
        key_prefix=prefix,
        key_hash=key_hash,
        max_file_size_bytes=old.max_file_size_bytes,
        max_pages=old.max_pages,
        rate_limit_per_minute=old.rate_limit_per_minute,
    )
    db.add(new)
    await db.commit()
    await db.refresh(new)
    return envelope(
        request,
        _out(new, raw_key=raw, rotated_from=old.id),
        status_code=201,
    )
