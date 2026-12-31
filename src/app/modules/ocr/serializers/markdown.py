from __future__ import annotations

from typing import cast

from app.modules.ocr.serializers.common import projected_base
from app.modules.ocr.serializers.layout_text import render_page_layout
from app.modules.ocr.serializers.types import JsonDict, JsonList


def project_markdown(result: JsonDict) -> JsonDict:
    pages: dict[object, JsonDict] = {
        cast(JsonDict, p).get("page"): cast(JsonDict, p)
        for p in cast(JsonList, result.get("pages") or [])
    }
    tables: dict[object, JsonDict] = {
        cast(JsonDict, t).get("id"): cast(JsonDict, t)
        for t in cast(JsonList, result.get("tables") or [])
    }
    layout = cast(JsonList, result.get("layout") or [])
    out: list[str] = []
    current_page: int | None = None

    if layout:
        for block_any in layout:
            block = cast(JsonDict, block_any)
            page_num = _page_num(block)
            if page_num != current_page and current_page is not None and page_num is not None:
                out.extend([f"<!-- page {page_num} -->", ""])
            current_page = page_num if page_num is not None else current_page
            out.extend(_render_block(block, pages, tables))
    else:
        for page_any in cast(JsonList, result.get("pages") or []):
            out.extend([render_page_layout(cast(JsonDict, page_any)), ""])

    return projected_base(result, "markdown", content="\n".join(out).strip())


def _page_num(block: JsonDict) -> int | None:
    raw = block.get("page")
    return raw if isinstance(raw, int) else None


def _render_block(
    block: JsonDict, pages: dict[object, JsonDict], tables: dict[object, JsonDict]
) -> list[str]:
    if block.get("type") == "table":
        rendered = render_table(tables.get(block.get("table_ref")))
        return rendered + [""] if rendered else []
    text = block_text(block, pages)
    return [text, ""] if text else []


def block_text(block: JsonDict, pages: dict[object, JsonDict]) -> str:
    page = pages.get(block.get("page"), {})
    page_lines = cast(JsonList, page.get("lines") or [])
    indices = cast(JsonList, block.get("line_indices") or [])
    picked = [_line_text(page_lines, idx) for idx in indices]
    picked = [text for text in picked if text]
    if picked:
        return "\n".join(picked)
    return str(block.get("text") or "").strip()


def _line_text(page_lines: JsonList, idx: object) -> str:
    if not isinstance(idx, int) or idx < 0 or idx >= len(page_lines):
        return ""
    line = cast(JsonDict, page_lines[idx])
    return str(line.get("text", "")).strip()


def render_table(table: JsonDict | None) -> list[str]:
    if not table:
        return []
    rows = cast(JsonList, table.get("rows") or [])
    if not rows:
        return []
    normalized = _normalize_rows(rows)
    width = max((len(row) for row in normalized), default=0)
    if width == 0:
        return []
    normalized = [row + [""] * (width - len(row)) for row in normalized]
    header = normalized[0]
    body = normalized[1:]
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * width) + "|"]
    lines.extend("| " + " | ".join(row) + " |" for row in body)
    return lines


def _normalize_rows(rows: JsonList) -> list[list[str]]:
    normalized: list[list[str]] = []
    for row_any in rows:
        row = cast(list[object], row_any)
        normalized.append([str(cell).strip() for cell in row])
    return normalized
