# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

os.environ.setdefault("APP_NAME", "ocr-gateway-service")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("HOST", "127.0.0.1")
os.environ.setdefault("PORT", "8012")
os.environ.setdefault("API_PREFIX", "/api/v1")
os.environ.setdefault("CORS_ORIGINS", '["http://localhost:3000"]')
TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://zaid@/ocr_gateway_test?host=/var/run/postgresql",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("LOG_ENABLED", "false")
os.environ.setdefault("LOG_LEVEL", "INFO")
os.environ.setdefault("LOG_FORMAT", "json")
os.environ.setdefault("LOG_DESTINATION", "stdout")
os.environ.setdefault("LOG_MAX_BYTES", "10485760")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
os.environ.setdefault("RATE_LIMIT_REQUESTS", "120")
os.environ.setdefault("RATE_LIMIT_WINDOW_SECONDS", "60")
os.environ.setdefault("BOOTSTRAP_TOKEN", "test-bootstrap-token-123456")
os.environ.setdefault("WEBHOOK_SIGNING_SECRET", "test-webhook-signing-secret-0123456789")
os.environ.setdefault("WORKER_HEARTBEAT_TTL_SECONDS", "30")
os.environ.setdefault("JOB_HEARTBEAT_INTERVAL_SECONDS", "60")
os.environ.setdefault("JOB_RECONCILE_INTERVAL_SECONDS", "60")

import app.db.models as _models  # noqa: E402,F401
from app.config import settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import get_db_session  # noqa: E402
from app.main import app  # noqa: E402

_ = _models

DATABASE_URL = os.environ["DATABASE_URL"]
TABLE_NAMES = ", ".join(sorted(Base.metadata.tables.keys()))


@pytest.fixture(scope="session", autouse=True)
def _schema() -> None:
    async def setup() -> None:
        engine = create_async_engine(DATABASE_URL, poolclass=NullPool)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)
        await engine.dispose()

    asyncio.run(setup())


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[TestClient]:
    engine = create_async_engine(DATABASE_URL, poolclass=NullPool)
    session_local = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def init_models() -> None:
        async with engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE TABLE {TABLE_NAMES} RESTART IDENTITY CASCADE"))

    async def override_db() -> AsyncIterator[AsyncSession]:
        async with session_local() as session:
            yield session

    asyncio.run(init_models())
    monkeypatch.setattr(settings, "ocr_provider", "fake")
    monkeypatch.setattr(settings, "ocr_temp_dir", str(tmp_path / "ocr-temp"))
    monkeypatch.setattr(settings, "sync_timeout_seconds", 10.0)
    monkeypatch.setattr(settings, "sync_poll_interval_seconds", 0.05)
    monkeypatch.setattr(settings, "pdf_dpi", 72)
    app.dependency_overrides[get_db_session] = override_db
    with TestClient(app) as test_client:
        test_client.session_factory = session_local  # type: ignore[attr-defined]
        yield test_client
    app.dependency_overrides.clear()
    asyncio.run(engine.dispose())
