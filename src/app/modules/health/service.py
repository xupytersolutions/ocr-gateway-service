import asyncio
import time
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.config import settings

_started_at = time.monotonic()


def _uptime_seconds() -> int:
    return int(time.monotonic() - _started_at)


def liveness_payload() -> dict[str, object]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "timestamp": datetime.now(UTC).isoformat(),
        "uptimeSeconds": _uptime_seconds(),
    }


async def _check_database() -> dict[str, object]:
    started = time.monotonic()
    status = "ok"
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    try:
        async with asyncio.timeout(2):
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
    except Exception:
        status = "fail"
    finally:
        await engine.dispose()
    return {
        "name": "database",
        "status": status,
        "latencyMs": int((time.monotonic() - started) * 1000),
    }


async def readiness_payload() -> tuple[dict[str, object], int]:
    checks = [await _check_database()]
    ok = all(check["status"] == "ok" for check in checks)
    payload: dict[str, object] = {
        "status": "ok" if ok else "degraded",
        "service": settings.app_name,
        "timestamp": datetime.now(UTC).isoformat(),
        "uptimeSeconds": _uptime_seconds(),
        "checks": checks,
    }
    return payload, (200 if ok else 503)
