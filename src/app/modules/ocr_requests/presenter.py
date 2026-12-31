from __future__ import annotations

from app.db.models.ocr import OcrRequest
from app.modules.ocr.serializers import project_result


def request_out(row: OcrRequest, *, response_format: str = "full") -> dict[str, object]:
    result = row.result if isinstance(row.result, dict) else None
    return {
        "id": str(row.id),
        "status": row.status,
        "mode": row.mode,
        "application_id": str(row.application_id),
        "idempotency_key": row.idempotency_key,
        "filename": row.filename,
        "error": row.error,
        "result": project_result(result, response_format),
    }
