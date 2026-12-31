import asyncio
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.db.models.ocr import OcrRequest
from app.modules.ocr import storage
from app.modules.ocr.errors import ProviderExecutionError
from app.modules.ocr.factory import get_provider, get_table_provider
from app.modules.ocr.service import process_document
from app.modules.ocr_requests import repository

logger = get_logger("app.worker.processor")

_provider_cache: dict[str, Any] = {}


def _cached_provider() -> Any:
    key = settings.ocr_provider
    if key not in _provider_cache:
        _provider_cache[key] = get_provider()
    return _provider_cache[key]


SessionFactory = async_sessionmaker[AsyncSession]


async def process_next_job(
    session_factory: SessionFactory,
    worker_id: str,
    lease_seconds: int = 300,
) -> bool:
    async with session_factory() as session:
        job = await repository.claim_next_job(session, worker_id, lease_seconds)
        if job is None:
            return False
        request = await session.get(OcrRequest, job.request_id)
        if request is None:
            return True
        payload: dict[str, Any] = request.payload or {}
        job_id = job.id
        request_id = request.id
    try:
        data = storage.load_document(str(payload.get("temp_path", "")))
        result = await asyncio.to_thread(
            process_document,
            data,
            str(payload.get("format", "")),
            max_pages=int(payload.get("max_pages", settings.max_pdf_pages)),
            provider=_cached_provider(),
            table_provider=get_table_provider(),
            profile=payload.get("profile", "auto"),
            language_hint=payload.get("language_hint"),
        )
        async with session_factory() as session:
            job_row = await _load_job(session, job_id)
            if job_row is not None:
                await repository.complete_job(session, job_row, result.model_dump())
        storage.delete_request_files(request_id)
        logger.info("job completed", extra={"extra_fields": {"request_id": str(request_id)}})
    except AppError as exc:
        error: dict[str, object] = {
            "code": exc.code,
            "message": exc.message,
            "status_code": exc.status_code,
        }
        async with session_factory() as session:
            job_row = await _load_job(session, job_id)
            if job_row is not None and await repository.fail_job(session, job_row, error):
                storage.delete_request_files(request_id)
    except Exception:
        logger.exception("job failed unexpectedly")
        error: dict[str, object] = {
            "code": ProviderExecutionError().code,
            "message": ProviderExecutionError().message,
            "status_code": ProviderExecutionError().status_code,
        }
        async with session_factory() as session:
            job_row = await _load_job(session, job_id)
            if job_row is not None and await repository.fail_job(session, job_row, error):
                storage.delete_request_files(request_id)
    return True


async def _load_job(session: AsyncSession, job_id: Any) -> Any:
    from app.db.models.ocr import Job

    return await session.get(Job, job_id)


async def run_loop(session_factory: SessionFactory, worker_id: str) -> None:
    while True:
        try:
            did_work = await process_next_job(session_factory, worker_id)
        except Exception:
            logger.exception("worker loop iteration failed")
            did_work = False
        if not did_work:
            removed = storage.sweep_expired(settings.temp_ttl_seconds)
            if removed:
                logger.info("temp sweep removed dirs", extra={"extra_fields": {"removed": removed}})
            await asyncio.sleep(0.5)
