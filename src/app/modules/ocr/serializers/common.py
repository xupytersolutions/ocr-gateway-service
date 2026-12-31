from __future__ import annotations

from typing import Any, cast

from app.modules.ocr.serializers.types import JsonDict, JsonList


def projected_base(result: JsonDict, fmt: str, **extra: Any) -> JsonDict:
    pages = cast(JsonList, result.get("pages") or [])
    return {
        "format": fmt,
        "page_count": len(pages),
        "language_detected": result.get("language_detected"),
        "warnings": cast(JsonList, result.get("warnings") or []),
        **extra,
    }
