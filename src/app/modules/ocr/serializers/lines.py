from __future__ import annotations

from typing import cast

from app.modules.ocr.serializers.common import projected_base
from app.modules.ocr.serializers.geometry import quad_bbox
from app.modules.ocr.serializers.types import JsonDict, JsonList


def project_lines(result: JsonDict) -> JsonDict:
    lines: list[JsonDict] = []
    index = 0
    for page_any in cast(JsonList, result.get("pages") or []):
        page = cast(JsonDict, page_any)
        page_num = page.get("page")
        for line_any in cast(JsonList, page.get("lines") or []):
            line = cast(JsonDict, line_any)
            index += 1
            box = cast(JsonList, line.get("box") or [])
            bbox = quad_bbox(box) if box else [0.0, 0.0, 0.0, 0.0]
            lines.append(
                {
                    "page": page_num,
                    "index": index,
                    "text": str(line.get("text", "")),
                    "confidence": round(float(line.get("score", 0.0) or 0.0), 4),
                    "bbox": bbox,
                }
            )
    return projected_base(result, "lines", lines=lines)
