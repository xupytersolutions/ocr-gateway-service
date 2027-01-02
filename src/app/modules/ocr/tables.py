# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""Canonical table assembly: word/char cell assignment and region fallbacks.

Pure geometry plus OpenCV ruling-line detection (image array in, boxes out).
Model-backed adapters live in ``infrastructure/ocr/tables/``.
"""

import statistics

from app.modules.ocr.contract import BBox, CellBox
from app.modules.ocr.table_geometry import (
    center_cell,
    offset_word,
    overlap_area,
    rect_of,
    word_straddles_cells,
)
from app.modules.ocr.types import OcrLine, WordBox


def _merge_line_fragments(line: OcrLine) -> list[WordBox]:
    """Merge same-line word fragments that the recognized text joins without
    a space (e.g. RapidOCR splits ``Amount`` into ``Am``/``ount`` and merges
    ``RateAmount`` across a cell border). A space in the line text between
    consecutive words marks a real word break.
    """
    merged: list[WordBox] = []
    cursor = 0
    text = line.text
    for word in line.words:
        start = text.find(word.text, cursor)
        if start < 0:
            return list(line.words)
        gap = text[cursor:start]
        if merged and " " not in gap:
            prev = merged[-1]
            x0 = min(min(p[0] for p in prev.box), min(p[0] for p in word.box))
            y0 = min(min(p[1] for p in prev.box), min(p[1] for p in word.box))
            x1 = max(max(p[0] for p in prev.box), max(p[0] for p in word.box))
            y1 = max(max(p[1] for p in prev.box), max(p[1] for p in word.box))
            merged[-1] = WordBox(
                text=prev.text + word.text,
                score=min(prev.score, word.score),
                box=[[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
            )
        else:
            merged.append(word)
        cursor = start + len(word.text)
    return merged


def line_words(line: OcrLine) -> list[WordBox]:
    """Word boxes for a line; synthesize evenly split boxes when absent."""
    if line.words:
        return _merge_line_fragments(line)
    if not line.box or not line.text.strip():
        return []
    x0, y0, x1, y1 = rect_of(line.box)
    parts = line.text.split()
    if not parts:
        return []
    total = sum(len(part) for part in parts) + max(len(parts) - 1, 0)
    cursor = x0
    width = max(x1 - x0, 1.0)
    words: list[WordBox] = []
    for index, part in enumerate(parts):
        span = width * len(part) / max(total, 1)
        words.append(
            WordBox(
                text=part,
                score=line.score,
                box=[[cursor, y0], [cursor + span, y0], [cursor + span, y1], [cursor, y1]],
            )
        )
        cursor += span + (width / max(total, 1) if index < len(parts) - 1 else 0.0)
    return words


def collect_words(lines: list[OcrLine], region: BBox) -> list[WordBox]:
    """Words whose center lies in region, shifted into crop coordinates."""
    rx0, ry0, rx1, ry1 = region
    out: list[WordBox] = []
    for line in lines:
        for word in line_words(line):
            x0, y0, x1, y1 = rect_of(word.box)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if rx0 - 2 <= cx <= rx1 + 2 and ry0 - 2 <= cy <= ry1 + 2:
                out.append(offset_word(word, -rx0, -ry0))
    return out


def collect_chars(lines: list[OcrLine], region: BBox) -> list[WordBox]:
    rx0, ry0, rx1, ry1 = region
    out: list[WordBox] = []
    for line in lines:
        for char in line.chars:
            x0, y0, x1, y1 = rect_of(char.box)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if rx0 - 2 <= cx <= rx1 + 2 and ry0 - 2 <= cy <= ry1 + 2:
                out.append(offset_word(char, -rx0, -ry0))
    return out


def _chars_of(word: WordBox, chars: list[WordBox]) -> list[WordBox]:
    wx0, wy0, wx1, wy1 = rect_of(word.box)
    inside: list[WordBox] = []
    for char in chars:
        x0, y0, x1, y1 = rect_of(char.box)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if wx0 - 2 <= cx <= wx1 + 2 and wy0 - 2 <= cy <= wy1 + 2:
            inside.append(char)
    inside.sort(key=lambda c: (round(rect_of(c.box)[1]), rect_of(c.box)[0]))
    return inside


def _join_chars(chars: list[WordBox]) -> str:
    # Chars of a single word carry no spaces; gaps between estimated char
    # boxes are unreliable (they produced spurious splits like "Am ount").
    return "".join(char.text for char in chars)


def assign_words(
    cells: list[CellBox],
    words: list[WordBox],
    chars: list[WordBox] | None = None,
) -> tuple[list[str], list[float]]:
    """Assign word boxes to cells; split border-straddling words by chars.

    Char boxes (when supplied) split only straddling words; whole words keep
    word-level assignment. Without chars, straddling words are split across
    cells proportionally to covered width/height.
    """
    items: list[list[tuple[BBox, str, float]]] = [[] for _ in cells]
    char_pool = chars or []
    for word in words:
        rect = rect_of(word.box)
        center = center_cell(rect, cells)
        if not word_straddles_cells(word, cells):
            target = center
            if target is None:
                overlaps = [overlap_area(rect, cell.bbox) for cell in cells]
                target = max(range(len(cells)), key=lambda i: overlaps[i]) if cells else None
            if target is not None:
                items[target].append((rect, word.text, word.score))
            continue
        word_chars = _chars_of(word, char_pool)
        if len(word_chars) >= 2:
            grouped: dict[int, list[WordBox]] = {}
            for char in word_chars:
                idx = center_cell(rect_of(char.box), cells)
                if idx is not None:
                    grouped.setdefault(idx, []).append(char)
            for idx, group in grouped.items():
                group.sort(key=lambda c: rect_of(c.box)[0])
                merged: BBox = (
                    min(rect_of(c.box)[0] for c in group),
                    min(rect_of(c.box)[1] for c in group),
                    max(rect_of(c.box)[2] for c in group),
                    max(rect_of(c.box)[3] for c in group),
                )
                score = sum(c.score for c in group) / len(group)
                items[idx].append((merged, _join_chars(group), score))
            continue
        # Proportional split along the dominant axis.
        candidates = [i for i, cell in enumerate(cells) if overlap_area(rect, cell.bbox) > 0.0]
        vertical = (rect[2] - rect[0]) >= (rect[3] - rect[1])
        candidates.sort(key=lambda i: cells[i].bbox[0] if vertical else cells[i].bbox[1])
        spans = []
        for idx in candidates:
            cell_rect = cells[idx].bbox
            if vertical:
                spans.append(max(0.0, min(rect[2], cell_rect[2]) - max(rect[0], cell_rect[0])))
            else:
                spans.append(max(0.0, min(rect[3], cell_rect[3]) - max(rect[1], cell_rect[1])))
        total_span = sum(spans) or 1.0
        cursor = 0
        for idx, span in zip(candidates, spans, strict=True):
            take = round(span / total_span * len(word.text))
            fragment = word.text[cursor : cursor + take] if take else ""
            cursor += take
            if fragment.strip():
                items[idx].append((cells[idx].bbox, fragment, word.score))
        if cursor < len(word.text) and candidates:
            tail = word.text[cursor:]
            if tail.strip():
                last = candidates[-1]
                items[last].append((cells[last].bbox, tail, word.score))
    texts: list[str] = []
    scores: list[float] = []
    for cell_items in items:
        if not cell_items:
            texts.append("")
            scores.append(0.0)
            continue
        heights = [max(r[3] - r[1], 1.0) for r, _, _ in cell_items]
        tol = max(statistics.median(heights) * 0.6, 4.0)
        ordered = sorted(cell_items, key=lambda it: (round(it[0][1] / tol), it[0][0]))
        texts.append(" ".join(" ".join(text.split()) for _, text, _ in ordered))
        scores.append(sum(score for _, _, score in cell_items) / len(cell_items))
    return texts, scores
