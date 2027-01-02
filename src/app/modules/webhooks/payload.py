from __future__ import annotations

from datetime import datetime
from uuid import UUID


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
