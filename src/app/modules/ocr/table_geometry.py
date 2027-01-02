from typing import Any

from app.modules.ocr.contract import BBox, CellBox
from app.modules.ocr.layout import bbox_of
from app.modules.ocr.types import WordBox


def rect_of(box: Any) -> BBox:
    return bbox_of(box)


def offset_word(word: WordBox, dx: float, dy: float) -> WordBox:
    return WordBox(
        text=word.text,
        score=word.score,
        box=[[x + dx, y + dy] for x, y in word.box],
    )


def overlap_area(a: BBox, b: BBox) -> float:
    width = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    height = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return width * height


def word_straddles_cells(word: WordBox, cells: list[CellBox]) -> bool:
    rect = rect_of(word.box)
    area = max((rect[2] - rect[0]) * (rect[3] - rect[1]), 1.0)
    hits = sum(1 for cell in cells if overlap_area(rect, cell.bbox) > 0.05 * area)
    return hits > 1


def center_cell(rect: BBox, cells: list[CellBox]) -> int | None:
    cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    best: int | None = None
    best_area = float("inf")
    for index, cell in enumerate(cells):
        x0, y0, x1, y1 = cell.bbox
        if x0 - 1 <= cx <= x1 + 1 and y0 - 1 <= cy <= y1 + 1:
            area = (x1 - x0) * (y1 - y0)
            if area < best_area:
                best, best_area = index, area
    if best is not None:
        return best
    # Center fell in the dead zone between structure cell boxes (misplaced
    # border): assign to the nearest cell center instead of dropping it.
    nearest: int | None = None
    nearest_dist = float("inf")
    for index, cell in enumerate(cells):
        x0, y0, x1, y1 = cell.bbox
        dist = ((x0 + x1) / 2 - cx) ** 2 + ((y0 + y1) / 2 - cy) ** 2
        if dist < nearest_dist:
            nearest, nearest_dist = index, dist
    return nearest
