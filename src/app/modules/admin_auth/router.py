from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.auth import AdminPrincipal, get_current_admin, require_csrf
from app.db.session import get_db_session
from app.modules.admin_auth.schemas import BootstrapRequest, LoginRequest
from app.modules.admin_auth.service import bootstrap_admin, login, logout
from app.shared.envelope import envelope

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


def _session_data(admin_id: str, email: str, csrf_token: str) -> dict[str, object]:
    return {"id": admin_id, "email": email, "csrfToken": csrf_token}


@router.post("/bootstrap", status_code=201)
async def bootstrap(
    request: Request,
    payload: BootstrapRequest,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    admin, session_token, csrf = await bootstrap_admin(
        db,
        email=payload.email,
        password=payload.password,
        bootstrap_token=payload.bootstrap_token,
    )
    response = envelope(
        request,
        _session_data(str(admin.id), admin.email, csrf),
        status_code=201,
    )
    _set_session_cookies(response, session_token=session_token, csrf_token=csrf)
    return response


@router.post("/login")
async def login_route(
    request: Request,
    payload: LoginRequest,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    admin, session_token, csrf = await login(db, email=payload.email, password=payload.password)
    response = envelope(request, _session_data(str(admin.id), admin.email, csrf))
    _set_session_cookies(response, session_token=session_token, csrf_token=csrf)
    return response


@router.post("/logout")
async def logout_route(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
    principal: Annotated[AdminPrincipal, Depends(require_csrf)],
) -> Response:
    await logout(db, session_id=principal.session.id)
    result = envelope(request, {"ok": True})
    _clear_session_cookies(result)
    return result


@router.get("/me")
async def me(
    request: Request,
    principal: Annotated[AdminPrincipal, Depends(get_current_admin)],
) -> Response:
    return envelope(
        request,
        _session_data(str(principal.admin.id), principal.admin.email, principal.session.csrf_token),
    )
