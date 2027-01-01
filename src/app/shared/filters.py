from __future__ import annotations

from app.core.errors import AppError


def parse_bool_filter(value: str | None, *, field: str) -> bool | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    if normalized in {"true", "1", "yes", "active"}:
        return True
    if normalized in {"false", "0", "no", "inactive"}:
        return False
    raise AppError(
        "VALIDATION_ERROR",
        f"{field} must be true or false",
        status_code=422,
        details=[
            {
                "code": "VALIDATION_ERROR",
                "message": f"{field} must be true or false",
                "field": f"filter.{field}",
            }
        ],
    )
