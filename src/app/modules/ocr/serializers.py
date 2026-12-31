from __future__ import annotations

from typing import Any, cast

JsonDict = dict[str, Any]
JsonList = list[Any]


def _quad_bbox(box: list[Any]) -> list[float]:
    points = cast(list[list[float]], box)
    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    return [round(min(xs), 2), round(min(ys), 2), round(max(xs), 2), round(max(ys), 2)]


def _page_width(page: JsonDict, items: list[JsonDict]) -> float:
    width = page.get("width")
    if isinstance(width, int | float) and width > 0:
        return float(width)
    max_x = max((float(i["x2"]) for i in items), default=1.0)
    return max_x if max_x > 0 else 1.0


def project_lines(result: JsonDict) -> JsonDict:
    lines: list[JsonDict] = []
    index = 0
    pages = cast(JsonList, result.get("pages") or [])
    for page_any in pages:
        page = cast(JsonDict, page_any)
        page_num = page.get("page")
        page_lines = cast(JsonList, page.get("lines") or [])
        for line_any in page_lines:
            line = cast(JsonDict, line_any)
            index += 1
            box = cast(list[Any], line.get("box") or [])
            bbox = _quad_bbox(box) if box else [0.0, 0.0, 0.0, 0.0]
            lines.append(
                {
                    "page": page_num,
                    "index": index,
                    "text": str(line.get("text", "")),
                    "confidence": round(float(line.get("score", 0.0) or 0.0), 4),
                    "bbox": bbox,
                }
            )
    return _projected_base(result, "lines", lines=lines)


def project_text(result: JsonDict) -> JsonDict:
    pages = cast(JsonList, result.get("pages") or [])
    chunks: list[str] = []
    for i, page_any in enumerate(pages):
        page = cast(JsonDict, page_any)
        if len(pages) > 1:
            chunks.append(f"--- page {page.get('page', i + 1)} ---")
        chunks.append(_render_page_layout(page))
    content = "\n".join(chunk for chunk in chunks if chunk).strip()
    return _projected_base(result, "text", content=content)


def project_markdown(result: JsonDict) -> JsonDict:
    pages = {
        cast(JsonDict, p).get("page"): cast(JsonDict, p)
        for p in cast(JsonList, result.get("pages") or [])
    }
    tables = {
        cast(JsonDict, t).get("id"): cast(JsonDict, t)
        for t in cast(JsonList, result.get("tables") or [])
    }
    layout = cast(JsonList, result.get("layout") or [])
    out: list[str] = []
    current_page: int | None = None

    if layout:
        for block_any in layout:
            block = cast(JsonDict, block_any)
            page_num_raw = block.get("page")
            page_num = page_num_raw if isinstance(page_num_raw, int) else None
            if page_num != current_page:
                if current_page is not None and page_num is not None:
                    out.append(f"<!-- page {page_num} -->")
                    out.append("")
                current_page = page_num
            btype = block.get("type")
            if btype == "table":
                table = tables.get(block.get("table_ref"))
                rendered = _render_table(table)
                if rendered:
                    out.extend(rendered)
                    out.append("")
            else:
                text = _block_text(block, pages)
                if text:
                    out.append(text)
                    out.append("")
    else:
        for page_any in cast(JsonList, result.get("pages") or []):
            out.append(_render_page_layout(cast(JsonDict, page_any)))
            out.append("")

    content = "\n".join(out).strip()
    return _projected_base(result, "markdown", content=content)


def project_result(result: JsonDict | None, fmt: str) -> JsonDict | None:
    if result is None:
        return None
    if fmt == "full":
        return result
    if fmt == "lines":
        return project_lines(result)
    if fmt == "markdown":
        return project_markdown(result)
    if fmt == "text":
        return project_text(result)
    return result


def project_result_model(result: Any, fmt: str) -> JsonDict | None:
    if result is None:
        return None
    dumped = cast(JsonDict, result.model_dump())
    return project_result(dumped, fmt)


def _projected_base(result: JsonDict, fmt: str, **extra: Any) -> JsonDict:
    pages = cast(JsonList, result.get("pages") or [])
    return {
        "format": fmt,
        "page_count": len(pages),
        "language_detected": result.get("language_detected"),
        "warnings": cast(JsonList, result.get("warnings") or []),
        **extra,
    }


def _block_text(block: JsonDict, pages: dict[Any, JsonDict]) -> str:
    page = pages.get(block.get("page"), {})
    page_lines = cast(JsonList, page.get("lines") or [])
    indices = cast(JsonList, block.get("line_indices") or [])
    picked: list[str] = []
    for idx in indices:
        if isinstance(idx, int) and 0 <= idx < len(page_lines):
            line = cast(JsonDict, page_lines[idx])
            text = str(line.get("text", "")).strip()
            if text:
                picked.append(text)
    if picked:
        return "\n".join(picked)
    return str(block.get("text") or "").strip()


def _render_table(table: JsonDict | None) -> list[str]:
    if not table:
        return []
    rows = cast(JsonList, table.get("rows") or [])
    if not rows:
        return []
    normalized: list[list[str]] = []
    for row_any in rows:
        row = cast(list[Any], row_any)
        normalized.append([str(cell).strip() for cell in row])
    width = max((len(row) for row in normalized), default=0)
    if width == 0:
        return []
    normalized = [row + [""] * (width - len(row)) for row in normalized]
    header = normalized[0]
    body = normalized[1:] if len(normalized) > 1 else []
    lines = [
        "| " + " | ".join(header) + " |",
        "|" + "|".join(["---"] * width) + "|",
    ]
    for row in body:
        lines.append("| " + " | ".join(row) + " |")
    return lines


def _render_page_layout(page: JsonDict, width_chars: int = 100) -> str:
    items: list[JsonDict] = []
    page_lines = cast(JsonList, page.get("lines") or [])
    for line_any in page_lines:
        line = cast(JsonDict, line_any)
        box = cast(list[Any], line.get("box") or [])
        if not box:
            continue
        x1, y1, x2, y2 = _quad_bbox(box)
        text = str(line.get("text", "")).strip()
        if not text:
            continue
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
    if not items:
        return str(page.get("text") or "").strip()

    scale = width_chars / max(_page_width(page, items), 1.0)
    items.sort(key=lambda i: (float(i["yc"]), float(i["x1"])))
    rows: list[list[JsonDict]] = []
    for item in items:
        placed = False
        for row in rows:
            row_y = sum(float(r["yc"]) for r in row) / len(row)
            tol = max(float(item["h"]), sum(float(r["h"]) for r in row) / len(row)) * 0.55
            if abs(float(item["yc"]) - row_y) <= tol:
                row.append(item)
                placed = True
                break
        if not placed:
            rows.append([item])

    rows.sort(key=lambda row: sum(float(i["yc"]) for i in row) / len(row))
    rendered: list[str] = []
    for row in rows:
        row.sort(key=lambda i: float(i["x1"]))
        buf: list[str] = [" "] * (width_chars + 60)
        for item in row:
            col = max(0, int(float(item["x1"]) * scale))
            for offset, ch in enumerate(str(item["text"])):
                pos = col + offset
                if pos >= len(buf):
                    buf.extend([" "] * (pos - len(buf) + 32))
                if buf[pos] != " " and ch == " ":
                    continue
                if buf[pos] != " " and ch != " ":
                    pos2 = pos
                    while pos2 < len(buf) and buf[pos2] != " ":
                        pos2 += 1
                    if pos2 >= len(buf):
                        buf.extend([" "] * 32)
                    buf[pos2] = ch
                    continue
                buf[pos] = ch
        rendered.append("".join(buf).rstrip())
    return "\n".join(rendered).rstrip()
