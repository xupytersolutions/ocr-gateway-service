from __future__ import annotations

import asyncio
import logging
import os
import socket

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import settings
from app.config.runtime import apply_worker_environment
from app.core.app_logging import configure_logging, get_logger
from app.db.models.ocr import WorkerHeartbeat
from app.db.session import SessionLocal

configure_logging(
    app_name=settings.app_name,
    log_enabled=settings.log_enabled,
    log_level=settings.log_level,
    log_format=settings.log_format,
)
logger = get_logger("app.worker")


async def _beat(worker_id: str, status: str) -> None:
    from app.core.security_utils import utcnow

    async with SessionLocal() as session:
        stmt = pg_insert(WorkerHeartbeat).values(
            worker_id=worker_id,
            status=status,
            last_heartbeat_at=utcnow(),
            meta={"pid": os.getpid(), "host": socket.gethostname()},
        )
        excluded = stmt.excluded
        stmt = stmt.on_conflict_do_update(
            index_elements=[WorkerHeartbeat.worker_id],
            set_={
                "status": excluded.status,
                "last_heartbeat_at": excluded.last_heartbeat_at,
                "meta": excluded.meta,
            },
        )
        await session.execute(stmt)
        await session.commit()


async def run_worker() -> None:
    worker_id = settings.worker_id or socket.gethostname()
    apply_worker_environment()
    logger.info(
        "worker starting",
        extra={
            "extra_fields": {
                "worker_id": worker_id,
                "max_concurrency": settings.ocr_max_concurrency,
                "malloc_arena_max": settings.malloc_arena_max,
            }
        },
    )

    async def heartbeat_loop() -> None:
        while True:
            try:
                await _beat(worker_id, "ready")
            except Exception:
                logger.exception("worker heartbeat failed")
            await asyncio.sleep(settings.worker_heartbeat_interval_seconds)

    from app.worker.dispatcher import run_webhook_loop
    from app.worker.maintenance import run_maintenance_loop
    from app.worker.processor import run_loop

    try:
        await asyncio.gather(
            heartbeat_loop(),
            run_loop(SessionLocal, worker_id),
            run_webhook_loop(SessionLocal, worker_id),
            run_maintenance_loop(SessionLocal),
        )
    finally:
        async with SessionLocal() as session:
            await session.execute(
                delete(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == worker_id)
            )
            await session.commit()


def run() -> None:
    try:
        asyncio.run(run_worker())
    except KeyboardInterrupt:
        logging.getLogger("app.worker").info("worker stopped")


if __name__ == "__main__":
    run()
