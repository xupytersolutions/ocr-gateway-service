from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.errors import AppError
from app.core.rate_limit import enforce_rate_limit
from app.core.security_utils import constant_time_equals, hash_token
from app.core.time_utils import utcnow
from app.db.models.admin import Admin, AdminSession
from app.db.models.application import ApiKey, Application
from app.db.session import get_db_session


class UnauthorizedError(AppError):
    def __init__(self, message: str = "Authentication required"):
        super().__init__(code="UNAUTHORIZED", message=message, status_code=401)


class ForbiddenError(AppError):
    def __init__(self, message: str = "Forbidden"):
        super().__init__(code="FORBIDDEN", message=message, status_code=403)


class CsrfError(AppError):
    def __init__(self, message: str = "Invalid CSRF token"):
        super().__init__(code="CSRF_INVALID", message=message, status_code=403)


@dataclass
class AdminPrincipal:
    admin: Admin
    session: AdminSession


@dataclass
class ApiPrincipal:
    application: Application
    api_key: ApiKey


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


async def get_current_admin(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> AdminPrincipal:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise UnauthorizedError()
    token_hash = hash_token(token)
    stmt = (
        select(AdminSession, Admin)
        .join(Admin, Admin.id == AdminSession.admin_id)
        .where(AdminSession.token_hash == token_hash)
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        raise UnauthorizedError()
    session, admin = row
    if session.revoked_at is not None or _as_utc(session.expires_at) <= utcnow():
        raise UnauthorizedError()
    if not admin.is_active:
        raise ForbiddenError("Admin account disabled")
    return AdminPrincipal(admin=admin, session=session)


def is_trusted_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin:
        return True
    normalized = origin.rstrip("/")
    allowed = {item.rstrip("/") for item in settings.cors_origins}
    same_origin = f"{request.url.scheme}://{request.url.netloc}".rstrip("/")
    return normalized in allowed or normalized == same_origin


def require_csrf(
    request: Request,
    principal: Annotated[AdminPrincipal, Depends(get_current_admin)],
    csrf_header: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> AdminPrincipal:
    if settings.csrf_enabled:
        if (
            not csrf_header
            or not constant_time_equals(csrf_header, principal.session.csrf_token)
            or not is_trusted_origin(request)
        ):
            raise CsrfError("Invalid CSRF token")
    request.state.admin_id = str(principal.admin.id)
    return principal


async def get_api_principal(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> ApiPrincipal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthorizedError("Missing bearer token")
    raw_key = authorization.split(" ", 1)[1].strip()
    if not raw_key:
        raise UnauthorizedError("Missing bearer token")
    key_hash = hash_token(raw_key)
    stmt = (
        select(ApiKey, Application)
        .join(Application, Application.id == ApiKey.application_id)
        .where(ApiKey.key_hash == key_hash)
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        raise UnauthorizedError("Invalid API key")
    api_key, application = row
    if not api_key.is_active or api_key.revoked_at is not None:
        raise UnauthorizedError("API key inactive")
    if not application.is_active:
        raise ForbiddenError("Application disabled")
    request.state.application_id = str(application.id)
    request.state.api_key_id = str(api_key.id)
    enforce_rate_limit(
        request,
        key_id=str(api_key.id),
        key_limit=api_key.rate_limit_per_minute,
    )
    api_key.usage_count = int(api_key.usage_count or 0) + 1
    api_key.last_used_at = utcnow()
    await db.commit()
    return ApiPrincipal(application=application, api_key=api_key)
