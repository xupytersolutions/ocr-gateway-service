from __future__ import annotations

from typing import cast

from app.modules.ocr.serializers.common import projected_base
from app.modules.ocr.serializers.geometry import page_width, quad_bbox
from app.modules.ocr.serializers.layout_canvas import render_rows
from app.modules.ocr.serializers.types import JsonDict, JsonList


def project_text(result: JsonDict) -> JsonDict:
    pages = cast(JsonList, result.get("pages") or [])
    chunks: list[str] = []
    for i, page_any in enumerate(pages):
        page = cast(JsonDict, page_any)
        if len(pages) > 1:
            chunks.append(f"--- page {page.get('page', i + 1)} ---")
        chunks.append(render_page_layout(page))
    content = "\n".join(chunk for chunk in chunks if chunk).strip()
    return projected_base(result, "text", content=content)


def render_page_layout(page: JsonDict, width_chars: int = 100) -> str:
    items = _collect_items(page)
    if not items:
        return str(page.get("text") or "").strip()

    scale = width_chars / max(page_width(page, items), 1.0)
    rows = _cluster_rows(items)
    return "\n".join(render_rows(rows, scale, width_chars)).rstrip()


def _collect_items(page: JsonDict) -> list[JsonDict]:
    items: list[JsonDict] = []
    for line_any in cast(JsonList, page.get("lines") or []):
        line = cast(JsonDict, line_any)
        box = cast(JsonList, line.get("box") or [])
        text = str(line.get("text", "")).strip()
        if not box or not text:
            continue
        x1, y1, x2, y2 = quad_bbox(box)
        items.append(
            {
                "text": text,
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "yc": (y1 + y2) / 2.0,
                "h": max(y2 - y1, 1.0),
            }
        )
    return items


def _cluster_rows(items: list[JsonDict]) -> list[list[JsonDict]]:
    sorted_items = sorted(items, key=lambda i: (float(i["yc"]), float(i["x1"])))
    rows: list[list[JsonDict]] = []
    for item in sorted_items:
        target = _matching_row(rows, item)
        if target is None:
            rows.append([item])
        else:
            target.append(item)
    rows.sort(key=lambda row: sum(float(i["yc"]) for i in row) / len(row))
    return rows


def _matching_row(rows: list[list[JsonDict]], item: JsonDict) -> list[JsonDict] | None:
    for row in rows:
        row_y = sum(float(r["yc"]) for r in row) / len(row)
        tol = max(float(item["h"]), sum(float(r["h"]) for r in row) / len(row)) * 0.55
        if abs(float(item["yc"]) - row_y) <= tol:
            return row
    return None
