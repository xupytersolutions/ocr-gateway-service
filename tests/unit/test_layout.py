# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

from app.modules.ocr.layout import build_blocks, reading_order
from app.modules.ocr.types import OcrLine


def _line(text: str, x0: float, y0: float, x1: float, y1: float) -> OcrLine:
    return OcrLine(
        text=text,
        score=0.99,
        box=[[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
    )


def test_reading_order_two_columns() -> None:
    # Interleaved by y in input order; column-aware order must finish left column first.
    lines = [
        _line("left-1", 10, 10, 300, 40),
        _line("right-1", 500, 12, 790, 42),
        _line("left-2", 10, 60, 300, 90),
        _line("right-2", 500, 62, 790, 92),
        _line("left-3", 10, 110, 300, 140),
        _line("right-3", 500, 112, 790, 142),
    ]
    order = reading_order(lines)
    assert [lines[i].text for i in order] == [
        "left-1",
        "left-2",
        "left-3",
        "right-1",
        "right-2",
        "right-3",
    ]


def test_reading_order_single_column_sorts_by_y_then_x() -> None:
    lines = [
        _line("second", 10, 100, 300, 130),
        _line("first", 10, 10, 300, 40),
    ]
    assert [lines[i].text for i in reading_order(lines)] == ["first", "second"]


def test_build_blocks_groups_close_lines() -> None:
    lines = [
        _line("alpha", 10, 10, 300, 40),
        _line("beta", 10, 55, 300, 85),
        _line("far", 10, 300, 300, 330),
    ]
    blocks = build_blocks(lines, page=1)
    assert blocks[0].text == "alpha beta"
    assert blocks[0].line_indices == [0, 1]
    assert blocks[1].text == "far"
    assert blocks[0].id == "p1-b0"
