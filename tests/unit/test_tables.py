# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import numpy as np
import pytest

from app.modules.ocr.table_regions import ruling_cells, ruling_grid
from app.modules.ocr.tables import assign_words, word_straddles_cells
from tests.unit.table_fixtures import grid, word


def test_assign_words_by_center() -> None:
    cells = grid((0.0, 100.0, 200.0), (0.0, 50.0, 100.0))
    words = [
        word("Description", 10, 10, 90, 40),
        word("Qty", 110, 10, 190, 40),
        word("Service", 10, 60, 60, 90),
        word("2", 110, 60, 130, 90),
    ]
    texts, scores = assign_words(cells, words)
    assert texts == ["Description", "Qty", "Service", "2"]
    assert all(score > 0.9 for score in scores)


def test_assign_straddling_word_split_by_chars() -> None:
    cells = grid((0.0, 100.0, 200.0), (0.0, 50.0))
    word_item = word("25,000.0Rs", 70, 10, 130, 40)
    assert word_straddles_cells(word_item, cells)
    chars = [word(ch, 70 + i * 6, 10, 76 + i * 6, 40) for i, ch in enumerate("25,000.0Rs")]
    texts, _ = assign_words(cells, [word_item], chars)
    assert texts == ["25,00", "0.0Rs"]


def test_assign_straddling_word_proportional_without_chars() -> None:
    cells = grid((0.0, 100.0, 200.0), (0.0, 50.0))
    word_item = word("25,000.0Rs", 70, 10, 130, 40)
    texts, _ = assign_words(cells, [word_item])
    assert "".join(texts) == "25,000.0Rs"
    assert texts[0] and texts[1]


def test_assign_char_joining_inserts_space_on_large_gap() -> None:
    cells = grid((0.0, 200.0), (0.0, 50.0))
    word_item = word("Rs 5", 10, 10, 190, 40)
    chars = [word("R", 10, 10, 20, 40), word("s", 20, 10, 30, 40), word("5", 80, 10, 90, 40)]
    texts, _ = assign_words(cells, [word_item], chars)
    assert texts == ["Rs 5"]


def test_ruling_grid_and_cells_on_synthetic_table() -> None:
    import cv2

    img = np.full((400, 800, 3), 255, dtype=np.uint8)
    for x in (100, 300, 500, 700):
        cv2.line(img, (x, 50), (x, 350), (0, 0, 0), 2)
    for y in (50, 150, 250, 350):
        cv2.line(img, (100, y), (700, y), (0, 0, 0), 2)
    ruling = ruling_grid(img)
    assert ruling is not None
    xs, ys = ruling
    assert len(xs) == 4 and len(ys) == 4
    assert xs[0] == pytest.approx(100, abs=3)
    cells = ruling_cells(xs, ys)
    assert len(cells) == 9
    assert cells[0].row == 0 and cells[0].col == 0


def test_ruling_grid_none_without_borders() -> None:
    img = np.full((400, 800, 3), 255, dtype=np.uint8)
    assert ruling_grid(img) is None
