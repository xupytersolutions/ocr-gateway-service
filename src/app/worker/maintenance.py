from __future__ import annotations

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.core.app_logging import get_logger
from app.modules.ocr import storage
from app.modules.ocr_requests import job_repository

logger = get_logger("app.worker.maintenance")

SessionFactory = async_sessionmaker[AsyncSession]


async def run_maintenance_loop(session_factory: SessionFactory) -> None:
    while True:
        try:
            async with session_factory() as session:
                reclaimed = await job_repository.reclaim_expired_jobs(session)
            if reclaimed:
                logger.warning(
                    "reclaimed expired leased jobs",
                    extra={"extra_fields": {"count": reclaimed}},
                )
            removed = storage.sweep_expired(settings.temp_ttl_seconds)
            if removed:
                logger.info(
                    "temp sweep removed request dirs",
                    extra={"extra_fields": {"removed": removed}},
                )
        except Exception:
            logger.exception("maintenance iteration failed")
        await asyncio.sleep(settings.job_reconcile_interval_seconds)
