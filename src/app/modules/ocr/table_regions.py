# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""Table region/geometry fallbacks: ruling lines and word clusters (D4)."""

import statistics
from typing import Any

from app.modules.ocr.contract import BBox, CellBox
from app.modules.ocr.tables import line_words, rect_of
from app.modules.ocr.types import OcrLine, WordBox


def ruling_grid(arr: Any) -> tuple[list[float], list[float]] | None:
    """Detect ruling-line grid centers (xs, ys) on a page image array."""
    import cv2
    import numpy as np

    height, width = arr.shape[:2]
    gray = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (40, 1))
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 40))
    hlines = cv2.morphologyEx(bw, cv2.MORPH_OPEN, hk)
    vlines = cv2.morphologyEx(bw, cv2.MORPH_OPEN, vk)

    def centers(mask: Any, axis: int, min_px: float) -> list[float]:
        proj = mask.sum(axis=axis)
        idx = np.where(proj > 255 * min_px)[0]
        groups: list[list[int]] = []
        for value in idx:
            if groups and int(value) - groups[-1][-1] <= 3:
                groups[-1].append(int(value))
            else:
                groups.append([int(value)])
        return [float(np.mean(group)) for group in groups]

    xs = centers(vlines, 0, max(60.0, 0.15 * height))
    ys = centers(hlines, 1, 0.45 * width)
    if len(xs) < 3 or len(ys) < 3:
        return None
    return xs, ys


def ruling_cells(xs: list[float], ys: list[float]) -> list[CellBox]:
    cells: list[CellBox] = []
    for row in range(len(ys) - 1):
        for col in range(len(xs) - 1):
            cells.append(
                CellBox(
                    bbox=(xs[col], ys[row], xs[col + 1], ys[row + 1]),
                    row=row,
                    col=col,
                )
            )
    return cells


def cluster_region(lines: list[OcrLine]) -> BBox | None:
    """Word-cluster table candidate: a maximal aligned block of 3-12 rows."""
    words: list[WordBox] = []
    for line in lines:
        words.extend(line_words(line))
    if len(words) < 6:
        return None
    rects = [rect_of(word.box) for word in words]
    heights = [max(r[3] - r[1], 1.0) for r in rects]
    tol = max(statistics.median(heights) * 0.6, 4.0)
    rows: list[list[int]] = []
    for idx in sorted(range(len(rects)), key=lambda i: rects[i][1]):
        if rows and abs(rects[idx][1] - rects[rows[-1][0]][1]) <= tol:
            rows[-1].append(idx)
        else:
            rows.append([idx])
    # Column x0 clusters shared by >=3 rows.
    col_counts: dict[float, set[int]] = {}
    for row_no, row in enumerate(rows):
        seen: set[float] = set()
        for idx in row:
            key = round(rects[idx][0] / 15.0) * 15.0
            if key not in seen:
                col_counts.setdefault(key, set()).add(row_no)
                seen.add(key)
    columns = {key for key, hit in col_counts.items() if len(hit) >= 3}
    if len(columns) < 2:
        return None

    def row_cols(row: list[int]) -> set[float]:
        return {round(rects[i][0] / 15.0) * 15.0 for i in row} & columns

    best: tuple[int, list[int]] | None = None
    start = 0
    while start < len(rows):
        if len(row_cols(rows[start])) < 2:
            start += 1
            continue
        end = start
        while end + 1 < len(rows) and len(row_cols(rows[end + 1])) >= 2:
            end += 1
        length = end - start + 1
        if 3 <= length <= 12 and (best is None or length > best[0]):
            best = (length, list(range(start, end + 1)))
        start = end + 1
    if best is None:
        return None
    chosen = [rects[i] for row_no in best[1] for i in rows[row_no]]
    pad = statistics.median(heights) * 0.5
    return (
        max(min(r[0] for r in chosen) - pad, 0.0),
        max(min(r[1] for r in chosen) - pad, 0.0),
        max(r[2] for r in chosen) + pad,
        max(r[3] for r in chosen) + pad,
    )


def crop_region(arr: Any, region: BBox) -> Any:
    height, width = arr.shape[:2]
    x0 = max(int(region[0]), 0)
    y0 = max(int(region[1]), 0)
    x1 = min(int(region[2]), width)
    y1 = min(int(region[3]), height)
    if x1 - x0 < 20 or y1 - y0 < 20:
        return None
    return arr[y0:y1, x0:x1]


def ruling_cells_in(grid: tuple[list[float], list[float]], region: BBox) -> list[CellBox]:
    xs, ys = grid
    cells: list[CellBox] = []
    for cell in ruling_cells(xs, ys):
        x0, y0, x1, y1 = cell.bbox
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if region[0] - 2 <= cx <= region[2] + 2 and region[1] - 2 <= cy <= region[3] + 2:
            cells.append(
                CellBox(
                    bbox=(x0 - region[0], y0 - region[1], x1 - region[0], y1 - region[1]),
                    row=cell.row,
                    col=cell.col,
                )
            )
    # Renumber rows/cols to the kept block so the emitted grid is dense.
    if not cells:
        return cells
    min_row = min(c.row for c in cells)
    min_col = min(c.col for c in cells)
    return [CellBox(bbox=c.bbox, row=c.row - min_row, col=c.col - min_col) for c in cells]
