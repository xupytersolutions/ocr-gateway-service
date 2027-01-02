from __future__ import annotations

from app.modules.ocr.serializers.types import JsonDict


def render_rows(rows: list[list[JsonDict]], scale: float, width_chars: int) -> list[str]:
    rendered: list[str] = []
    for row in rows:
        row.sort(key=lambda i: float(i["x1"]))
        buf: list[str] = [" "] * (width_chars + 60)
        for item in row:
            col = max(0, int(float(item["x1"]) * scale))
            _place_text(buf, col, str(item["text"]))
        rendered.append("".join(buf).rstrip())
    return rendered


def _place_text(buf: list[str], col: int, text: str) -> None:
    for offset, ch in enumerate(text):
        pos = col + offset
        _ensure_width(buf, pos)
        if buf[pos] != " " and ch == " ":
            continue
        if buf[pos] != " " and ch != " ":
            _place_collision(buf, pos, ch)
            continue
        buf[pos] = ch


def _place_collision(buf: list[str], pos: int, ch: str) -> None:
    pos2 = pos
    while pos2 < len(buf) and buf[pos2] != " ":
        pos2 += 1
    _ensure_width(buf, pos2)
    buf[pos2] = ch


def _ensure_width(buf: list[str], pos: int) -> None:
    if pos >= len(buf):
        buf.extend([" "] * (pos - len(buf) + 32))
