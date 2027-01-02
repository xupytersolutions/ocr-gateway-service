from __future__ import annotations

from dataclasses import dataclass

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


@dataclass(frozen=True)
class RequestResult:
    data: dict[str, object]
    idempotent: bool = False
    deduped_by: str | None = None
    async_converted: bool = False

    def response_data(self) -> dict[str, object]:
        payload = dict(self.data)
        payload["idempotent"] = self.idempotent
        if self.deduped_by is not None:
            payload["deduped_by"] = self.deduped_by
        if self.async_converted:
            payload["async_converted"] = True
        return payload
