from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import AdminPrincipal, get_current_admin, require_csrf
from app.db.session import get_db_session
from app.modules.admin_auth.schemas import BootstrapRequest, LoginRequest
from app.modules.admin_auth.service import bootstrap_admin, login, logout

router = APIRouter(prefix="/admin/auth", tags=["admin-auth"])


def _set_session_cookies(response: Response, *, session_token: str, csrf_token: str) -> None:
    max_age = settings.session_ttl_hours * 3600
    response.set_cookie(
        settings.session_cookie_name,
        session_token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        settings.csrf_cookie_name,
        csrf_token,
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_session_cookies(response: Response) -> None:
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")


def _session_payload(admin_id: str, email: str, csrf_token: str) -> dict[str, object]:
    return {
        "data": {"id": admin_id, "email": email},
        "meta": {"csrfToken": csrf_token},
    }


@router.post("/bootstrap", status_code=201)
async def bootstrap(
    payload: BootstrapRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    admin, session_token, csrf = await bootstrap_admin(
        db,
        email=payload.email,
        password=payload.password,
        bootstrap_token=payload.bootstrap_token,
    )
    _set_session_cookies(response, session_token=session_token, csrf_token=csrf)
    return _session_payload(str(admin.id), admin.email, csrf)


@router.post("/login")
async def login_route(
    payload: LoginRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, object]:
    admin, session_token, csrf = await login(db, email=payload.email, password=payload.password)
    _set_session_cookies(response, session_token=session_token, csrf_token=csrf)
    return _session_payload(str(admin.id), admin.email, csrf)


@router.post("/logout")
async def logout_route(
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    principal: Annotated[AdminPrincipal, Depends(require_csrf)],
) -> dict[str, object]:
    await logout(db, session_id=principal.session.id)
    _clear_session_cookies(response)
    return {"data": {"ok": True}, "meta": {}}


@router.get("/me")
async def me(
    principal: Annotated[AdminPrincipal, Depends(get_current_admin)],
) -> dict[str, object]:
    return _session_payload(
        str(principal.admin.id), principal.admin.email, principal.session.csrf_token
    )
