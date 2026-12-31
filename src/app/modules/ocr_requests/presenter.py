from __future__ import annotations

from app.db.models.ocr import OcrRequest


def request_out(row: OcrRequest) -> dict[str, object]:
    return {
        "id": str(row.id),
        "status": row.status,
        "mode": row.mode,
        "application_id": str(row.application_id),
        "idempotency_key": row.idempotency_key,
        "filename": row.filename,
        "error": row.error,
        "result": row.result,
    }
