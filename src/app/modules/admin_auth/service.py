from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.errors import AppError
from app.core.security_utils import generate_token, hash_password, hash_token, verify_password
from app.core.time_utils import expires_in, utcnow
from app.db.models.admin import Admin, AdminSession


class AuthConflictError(AppError):
    def __init__(self, message: str):
        super().__init__(code="AUTH_CONFLICT", message=message, status_code=409)


class AuthError(AppError):
    def __init__(self, message: str = "Invalid credentials"):
        super().__init__(code="INVALID_CREDENTIALS", message=message, status_code=401)


async def bootstrap_admin(
    db: AsyncSession, *, email: str, password: str, bootstrap_token: str
) -> tuple[Admin, str, str]:
    if bootstrap_token != settings.bootstrap_token:
        raise AuthError("Invalid bootstrap token")
    count = (await db.execute(select(func.count()).select_from(Admin))).scalar_one()
    if count > 0:
        raise AuthConflictError("Bootstrap already completed")
    admin = Admin(email=email.lower(), password_hash=hash_password(password), is_active=True)
    db.add(admin)
    await db.flush()
    session_token, csrf = await _create_session(db, admin)
    await db.commit()
    await db.refresh(admin)
    return admin, session_token, csrf


async def login(db: AsyncSession, *, email: str, password: str) -> tuple[Admin, str, str]:
    admin = (
        await db.execute(select(Admin).where(Admin.email == email.lower()))
    ).scalar_one_or_none()
    if admin is None or not admin.is_active or not verify_password(admin.password_hash, password):
        raise AuthError()
    session_token, csrf = await _create_session(db, admin)
    await db.commit()
    return admin, session_token, csrf


async def logout(db: AsyncSession, *, session_id: UUID) -> None:
    session = await db.get(AdminSession, session_id)
    if session and session.revoked_at is None:
        session.revoked_at = utcnow()
        await db.commit()


async def _create_session(db: AsyncSession, admin: Admin) -> tuple[str, str]:
    session_token = generate_token(32)
    csrf_token = generate_token(24)
    db.add(
        AdminSession(
            admin_id=admin.id,
            token_hash=hash_token(session_token),
            csrf_token=csrf_token,
            expires_at=expires_in(settings.session_ttl_hours),
        )
    )
    return session_token, csrf_token
