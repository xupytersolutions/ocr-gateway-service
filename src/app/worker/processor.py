import asyncio
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.core.app_logging import get_logger
from app.core.errors import AppError
from app.db.models.ocr import OcrRequest
from app.modules.ocr import storage
from app.modules.ocr.errors import ProviderExecutionError
from app.modules.ocr.factory import get_provider, get_table_provider
from app.modules.ocr.service import process_document
from app.modules.ocr_requests import completion, job_repository

logger = get_logger("app.worker.processor")

_provider_cache: dict[str, Any] = {}

SessionFactory = async_sessionmaker[AsyncSession]


def _cached_provider() -> Any:
    key = settings.ocr_provider
    if key not in _provider_cache:
        _provider_cache[key] = get_provider()
    return _provider_cache[key]


async def _heartbeat_loop(
    session_factory: SessionFactory,
    job_id: UUID,
    worker_id: str,
    lease_seconds: int,
    stop: asyncio.Event,
) -> None:
    while True:
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.job_heartbeat_interval_seconds)
            return
        except TimeoutError:
            pass
        try:
            async with session_factory() as session:
                await job_repository.heartbeat_job(session, job_id, worker_id, lease_seconds)
        except Exception:
            logger.exception(
                "job heartbeat failed", extra={"extra_fields": {"job_id": str(job_id)}}
            )


def _error_payload(exc: AppError) -> dict[str, object]:
    return {"code": exc.code, "message": exc.message, "status_code": exc.status_code}


def _unexpected_error() -> dict[str, object]:
    error = ProviderExecutionError()
    return {"code": error.code, "message": error.message, "status_code": error.status_code}


async def process_next_job(
    session_factory: SessionFactory,
    worker_id: str,
    lease_seconds: int | None = None,
) -> bool:
    lease = lease_seconds or settings.job_lease_seconds
    async with session_factory() as session:
        job = await job_repository.claim_next_job(session, worker_id, lease)
        if job is None:
            return False
        request = await session.get(OcrRequest, job.request_id)
        if request is None:
            return True
        payload: dict[str, Any] = request.payload or {}
        job_id = job.id
        request_id = request.id

    stop_heartbeat = asyncio.Event()
    heartbeat_task = asyncio.create_task(
        _heartbeat_loop(session_factory, job_id, worker_id, lease, stop_heartbeat)
    )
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
        outcome = await completion.complete_processing(
            session_factory,
            job_id=job_id,
            request_id=request_id,
            worker_id=worker_id,
            result=result.model_dump(),
        )
        if outcome == completion.OUTCOME_COMPLETED:
            storage.delete_request_files(request_id)
            logger.info("job completed", extra={"extra_fields": {"request_id": str(request_id)}})
        else:
            logger.warning(
                "job completion skipped: lease fence lost",
                extra={"extra_fields": {"job_id": str(job_id), "outcome": outcome}},
            )
    except AppError as exc:
        outcome = await completion.fail_processing(
            session_factory,
            job_id=job_id,
            request_id=request_id,
            worker_id=worker_id,
            error=_error_payload(exc),
        )
        if outcome == completion.OUTCOME_FAILED:
            storage.delete_request_files(request_id)
    except Exception:
        logger.exception("job failed unexpectedly")
        outcome = await completion.fail_processing(
            session_factory,
            job_id=job_id,
            request_id=request_id,
            worker_id=worker_id,
            error=_unexpected_error(),
        )
        if outcome == completion.OUTCOME_FAILED:
            storage.delete_request_files(request_id)
    finally:
        stop_heartbeat.set()
        heartbeat_task.cancel()
        try:
            await heartbeat_task
        except asyncio.CancelledError:
            pass
    return True


async def run_loop(session_factory: SessionFactory, worker_id: str) -> None:
    while True:
        try:
            did_work = await process_next_job(session_factory, worker_id)
        except Exception:
            logger.exception("worker loop iteration failed")
            did_work = False
        if not did_work:
            await asyncio.sleep(0.5)
