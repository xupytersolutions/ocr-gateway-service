from __future__ import annotations

from datetime import datetime
from uuid import UUID

EVENT_REQUEST_COMPLETED = "ocr.request.completed"
EVENT_REQUEST_FAILED = "ocr.request.failed"


def event_id_for(request_id: UUID) -> str:
    return f"evt_{request_id.hex}"


def build_event_envelope(
    *,
    request_id: UUID,
    event_type: str,
    data: dict[str, object],
    created_at: datetime,
) -> dict[str, object]:
    return {
        "id": event_id_for(request_id),
        "event": event_type,
        "created_at": created_at.isoformat(),
        "data": data,
    }
