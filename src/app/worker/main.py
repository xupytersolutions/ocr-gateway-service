from __future__ import annotations

import asyncio
import logging
import os
import socket

from sqlalchemy import delete

from app.config import settings
from app.core.logging import configure_logging, get_logger
from app.db.models.ocr import WorkerHeartbeat
from app.db.session import SessionLocal

configure_logging()
logger = get_logger("app.worker")


def _insert_stmt():
    if settings.database_url.startswith("postgresql"):
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        return pg_insert(WorkerHeartbeat)
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

    return sqlite_insert(WorkerHeartbeat)


async def _beat(worker_id: str, status: str) -> None:
    from app.core.security_utils import utcnow

    async with SessionLocal() as session:
        stmt = _insert_stmt().values(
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
    os.environ.setdefault("MALLOC_ARENA_MAX", str(settings.malloc_arena_max))
    os.environ.setdefault("OMP_NUM_THREADS", str(settings.ort_intra_op_threads))
    os.environ.setdefault("ORT_INTRA_OP_THREADS", str(settings.ort_intra_op_threads))
    os.environ.setdefault("ORT_INTER_OP_THREADS", str(settings.ort_inter_op_threads))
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
