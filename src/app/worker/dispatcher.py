from __future__ import annotations

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.core.app_logging import get_logger
from app.modules.webhooks.service import process_next_delivery

logger = get_logger("app.worker.webhooks")

SessionFactory = async_sessionmaker[AsyncSession]


async def run_webhook_loop(session_factory: SessionFactory, worker_id: str) -> None:
    while True:
        processed = 0
        try:
            while processed < settings.webhook_batch_size:
                did_work = await process_next_delivery(session_factory, worker_id)
                if not did_work:
                    break
                processed += 1
        except Exception:
            logger.exception("webhook loop iteration failed")
        if processed == 0:
            await asyncio.sleep(settings.webhook_poll_interval_seconds)
