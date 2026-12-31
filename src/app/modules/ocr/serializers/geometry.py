from __future__ import annotations

from typing import cast

from app.modules.ocr.serializers.types import JsonDict, JsonList


def quad_bbox(box: JsonList) -> list[float]:
    points = cast(list[list[float]], box)
    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    return [round(min(xs), 2), round(min(ys), 2), round(max(xs), 2), round(max(ys), 2)]


def page_width(page: JsonDict, items: list[JsonDict]) -> float:
    width = page.get("width")
    if isinstance(width, int | float) and width > 0:
        return float(width)
    max_x = max((float(i["x2"]) for i in items), default=1.0)
    return max_x if max_x > 0 else 1.0
