from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.config.constants import DEFAULT_WINDOW_HOURS, SERVICE_NAME
from app.core.errors import AppError, NotFoundError
from app.core.security_utils import utcnow
from app.db.models.application import Application
from app.modules.admin_overview import details_repository, repository


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def resolve_period(from_at: datetime | None, to_at: datetime | None) -> tuple[datetime, datetime]:
    end = _as_utc(to_at) if to_at is not None else utcnow()
    start = _as_utc(from_at) if from_at is not None else end - timedelta(hours=DEFAULT_WINDOW_HOURS)
    if start >= end:
        raise AppError(
            code="VALIDATION_ERROR",
            message="from must be before to",
            status_code=422,
            details=[
                {
                    "code": "VALIDATION_ERROR",
                    "message": "from must be before to",
                    "field": "from",
                }
            ],
        )
    return start, end


def _period(start: datetime, end: datetime) -> dict[str, str]:
    return {"from": start.isoformat(), "to": end.isoformat()}


def _application_out(app: Application) -> dict[str, object]:
    return {"id": str(app.id), "name": app.name, "slug": app.slug}


async def _service_details(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    application_id: UUID | None = None,
) -> dict[str, object]:
    jobs = await details_repository.get_job_details(
        session, start, end, application_id=application_id
    )
    webhooks = await details_repository.get_webhook_details(session, application_id=application_id)
    ocr = await details_repository.get_ocr_counts(
        session, start, end, application_id=application_id
    )
    workers = await details_repository.get_workers_online(session, utcnow())
    return {
        "jobs": jobs,
        "webhooks": webhooks,
        "workers_online": workers,
        "ocr_requests": ocr["ocr_requests"],
        "failed_requests": ocr["failed_requests"],
    }


async def _application_rows(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    metrics: dict[UUID, dict[str, object]],
    limit: int,
) -> tuple[list[dict[str, object]], int]:
    ids = list(metrics.keys())
    apps = await repository.get_applications(session, ids)
    decorated: list[tuple[tuple[int, str], UUID, dict[str, object]]] = []
    for app_id, data in metrics.items():
        app = apps.get(app_id)
        name = app.name if app is not None else str(app_id)
        slug = app.slug if app is not None else str(app_id)
        row = {
            "id": str(app_id),
            "name": name,
            "slug": slug,
            **data,
        }
        decorated.append(((-int(str(data["requests"])), name), app_id, row))
    decorated.sort(key=lambda item: item[0])
    total = len(decorated)
    selected = decorated[:limit]
    selected_ids = [item[1] for item in selected]
    ocr_counts = await details_repository.get_app_ocr_counts(session, start, end, selected_ids)
    job_counts = await details_repository.get_app_job_counts(session, selected_ids)
    rows: list[dict[str, object]] = []
    for _, app_id, row in selected:
        ocr = ocr_counts.get(app_id, {"ocr_requests": 0, "failed_requests": 0})
        jobs = job_counts.get(app_id, {"queued_jobs": 0, "processing_jobs": 0})
        rows.append({**row, **ocr, **jobs})
    return rows, total


async def build_service_overview(
    session: AsyncSession,
    start: datetime,
    end: datetime,
    limit: int,
) -> dict[str, object]:
    totals = await repository.get_core_metrics(session, start, end)
    metrics = await repository.get_app_metrics(session, start, end)
    rows, total = await _application_rows(session, start, end, metrics, limit)
    details = await _service_details(session, start, end)
    return {
        "service": SERVICE_NAME,
        "period": _period(start, end),
        "totals": totals,
        "by_application": rows,
        "by_application_total": total,
        "details": details,
    }


async def build_application_overview(
    session: AsyncSession,
    application_id: UUID,
    start: datetime,
    end: datetime,
) -> dict[str, object]:
    app = await session.get(Application, application_id)
    if app is None:
        raise NotFoundError("Application not found")
    totals = await repository.get_core_metrics(session, start, end, application_id=application_id)
    details = await _service_details(session, start, end, application_id=application_id)
    return {
        "service": SERVICE_NAME,
        "application": _application_out(app),
        "period": _period(start, end),
        "totals": totals,
        "details": details,
    }
