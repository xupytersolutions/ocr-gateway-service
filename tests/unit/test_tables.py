# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import numpy as np
import pytest

from app.infrastructure.ocr.tables.doclayout import decode_detections
from app.modules.ocr.contract import Capabilities, CellBox
from app.modules.ocr.errors import TableUnavailableError
from app.modules.ocr.table_regions import cluster_region, ruling_cells, ruling_grid
from app.modules.ocr.tables import assign_words, word_straddles_cells
from app.modules.ocr.types import OcrLine, ProviderOptions, ProviderResult, WordBox


def _word(text: str, x0: float, y0: float, x1: float, y1: float, score: float = 0.99) -> WordBox:
    return WordBox(
        text=text,
        score=score,
        box=[[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
    )


def _grid(cols: tuple[float, ...], rows_: tuple[float, ...]) -> list[CellBox]:
    cells: list[CellBox] = []
    for row in range(len(rows_) - 1):
        for col in range(len(cols) - 1):
            cells.append(
                CellBox(
                    bbox=(cols[col], rows_[row], cols[col + 1], rows_[row + 1]),
                    row=row,
                    col=col,
                )
            )
    return cells


def test_assign_words_by_center() -> None:
    cells = _grid((0.0, 100.0, 200.0), (0.0, 50.0, 100.0))
    words = [
        _word("Description", 10, 10, 90, 40),
        _word("Qty", 110, 10, 190, 40),
        _word("Service", 10, 60, 60, 90),
        _word("2", 110, 60, 130, 90),
    ]
    texts, scores = assign_words(cells, words)
    assert texts == ["Description", "Qty", "Service", "2"]
    assert all(score > 0.9 for score in scores)


def test_assign_straddling_word_split_by_chars() -> None:
    # The measured failure: "25,000.0Rs" merged across the Rate/Amount border.
    cells = _grid((0.0, 100.0, 200.0), (0.0, 50.0))
    word = _word("25,000.0Rs", 70, 10, 130, 40)
    assert word_straddles_cells(word, cells)
    chars = [_word(ch, 70 + i * 6, 10, 76 + i * 6, 40) for i, ch in enumerate("25,000.0Rs")]
    texts, _ = assign_words(cells, [word], chars)
    assert texts == ["25,00", "0.0Rs"]


def test_assign_straddling_word_proportional_without_chars() -> None:
    cells = _grid((0.0, 100.0, 200.0), (0.0, 50.0))
    word = _word("25,000.0Rs", 70, 10, 130, 40)
    texts, _ = assign_words(cells, [word])
    assert "".join(texts) == "25,000.0Rs"
    assert texts[0] and texts[1]


def test_assign_char_joining_inserts_space_on_large_gap() -> None:
    cells = _grid((0.0, 200.0), (0.0, 50.0))
    word = _word("Rs 5", 10, 10, 190, 40)
    chars = [_word("R", 10, 10, 20, 40), _word("s", 20, 10, 30, 40), _word("5", 80, 10, 90, 40)]
    texts, _ = assign_words(cells, [word], chars)
    # Whole word does not straddle a single cell, so word text wins.
    assert texts == ["Rs 5"]


def test_ruling_grid_and_cells_on_synthetic_table() -> None:
    import cv2

    img = np.full((400, 800, 3), 255, dtype=np.uint8)
    for x in (100, 300, 500, 700):
        cv2.line(img, (x, 50), (x, 350), (0, 0, 0), 2)
    for y in (50, 150, 250, 350):
        cv2.line(img, (100, y), (700, y), (0, 0, 0), 2)
    grid = ruling_grid(img)
    assert grid is not None
    xs, ys = grid
    assert len(xs) == 4 and len(ys) == 4
    assert xs[0] == pytest.approx(100, abs=3)
    cells = ruling_cells(xs, ys)
    assert len(cells) == 9
    assert cells[0].row == 0 and cells[0].col == 0


def test_ruling_grid_none_without_borders() -> None:
    img = np.full((400, 800, 3), 255, dtype=np.uint8)
    assert ruling_grid(img) is None


def test_cluster_region_finds_aligned_block() -> None:
    lines: list[OcrLine] = []
    for row in range(4):
        y = 100 + row * 60
        words = [
            _word("A", 100, y, 200, y + 30),
            _word("B", 400, y, 500, y + 30),
            _word("C", 700, y, 800, y + 30),
        ]
        lines.append(
            OcrLine(
                text="A B C",
                score=0.99,
                box=[
                    [100.0, float(y)],
                    [800.0, float(y)],
                    [800.0, float(y + 30)],
                    [100.0, float(y + 30)],
                ],
                words=words,
            )
        )
    region = cluster_region(lines)
    assert region is not None
    assert region[0] < 100 and region[1] < 100
    assert region[2] > 800 and region[3] > 270


def test_cluster_region_rejects_dense_text_block() -> None:
    # 30 aligned rows (dense page text) must not become a table candidate.
    lines: list[OcrLine] = []
    for row in range(30):
        y = 50 + row * 40
        lines.append(
            OcrLine(
                text="Word one two",
                score=0.99,
                box=[
                    [100.0, float(y)],
                    [900.0, float(y)],
                    [900.0, float(y + 25)],
                    [100.0, float(y + 25)],
                ],
                words=[
                    _word("Word", 100, y, 200, y + 25),
                    _word("one", 400, y, 500, y + 25),
                    _word("two", 700, y, 800, y + 25),
                ],
            )
        )
    assert cluster_region(lines) is None


def test_decode_detections_table_quad() -> None:
    # Rows are [label, score, quad x1,y1..x4,y4]; label 21 == "table".
    rows = np.array(
        [
            [21, 0.99, 78, 326, 1443, 326, 1443, 589, 78, 589],
            [22, 0.96, 10, 10, 100, 10, 100, 50, 10, 50],
            [21, 0.30, 0, 0, 500, 0, 500, 500, 0, 500],
            [21, 0.95, 80, 330, 1440, 330, 1440, 585, 80, 585],
            [21, 0.90, 2000, 2000, 2100, 2000, 2100, 2100, 2000, 2100],
        ],
        dtype=float,
    )
    regions = decode_detections(rows, 1600, 1100)
    # Low-score and fully out-of-page rows dropped; near-duplicate deduped.
    assert len(regions) == 1
    assert regions[0].bbox == (78.0, 326.0, 1443.0, 589.0)
    assert regions[0].confidence == pytest.approx(0.99)


def test_decode_detections_xyxy_rows() -> None:
    rows = np.array([[21, 0.8, 10, 20, 210, 220]], dtype=float)
    regions = decode_detections(rows, 800, 600)
    assert len(regions) == 1
    assert regions[0].bbox == (10.0, 20.0, 210.0, 220.0)


class _StubOcrProvider:
    name = "stub"
    model_id = "stub-1"

    def __init__(self) -> None:
        self.capabilities = Capabilities(
            word_box=True, char_box=True, rec_tiers=("small",), languages=("ch",)
        )
        self.char_calls = 0

    def health_check(self) -> bool:
        return True

    def execute(self, image_bytes: bytes, options: ProviderOptions) -> ProviderResult:
        if options.return_single_char_box:
            self.char_calls += 1
            chars = [_word(ch, 70 + i * 6, 10, 76 + i * 6, 40) for i, ch in enumerate("25,000.0Rs")]
            return ProviderResult(
                lines=[
                    OcrLine(
                        text="25,000.0Rs",
                        score=0.99,
                        box=[[0.0, 0.0], [200.0, 0.0], [200.0, 50.0], [0.0, 50.0]],
                        chars=chars,
                    )
                ]
            )
        # Page coords: crop offset is (50, 50), so crop x 70..130 / y 10..40.
        lines = [
            OcrLine(
                text="25,000.0Rs",
                score=0.99,
                box=[[120.0, 60.0], [180.0, 60.0], [180.0, 90.0], [120.0, 90.0]],
                words=[_word("25,000.0Rs", 120, 60, 180, 90)],
            )
        ]
        return ProviderResult(lines=lines)


def _bordered_png() -> bytes:
    import cv2

    from app.modules.ocr.preprocess import encode_png

    img = np.full((300, 400, 3), 255, dtype=np.uint8)
    for x in (50, 200, 350):
        cv2.line(img, (x, 50), (x, 250), (0, 0, 0), 2)
    for y in (50, 150, 250):
        cv2.line(img, (50, y), (350, y), (0, 0, 0), 2)
    return encode_png(img)


class _GridTableProvider:
    """Stub table provider: one region, 2x1 structure splitting at x=300."""

    name = "stub-table"

    def health_check(self) -> bool:
        return True

    def detect_regions(self, image_bytes: bytes):  # type: ignore[no-untyped-def]
        from app.modules.ocr.contract import TableRegion

        return [TableRegion(bbox=(50.0, 50.0, 350.0, 250.0), confidence=0.99)]

    def structure(self, crop_bytes: bytes):  # type: ignore[no-untyped-def]
        # Crop is the 300x200 region; split x at crop-relative 100.
        # Word "25,000.0Rs" sits at page x 120..180 => crop x 70..130 straddles.
        return [
            CellBox(bbox=(0.0, 0.0, 100.0, 200.0), row=0, col=0),
            CellBox(bbox=(100.0, 0.0, 300.0, 200.0), row=0, col=1),
        ]


class _FailingTableProvider(_GridTableProvider):
    def structure(self, crop_bytes: bytes):  # type: ignore[no-untyped-def]
        raise TableUnavailableError("no structure model")


def test_pipeline_emits_table_and_layout_table_block() -> None:
    from app.modules.ocr.service import process_document

    provider = _StubOcrProvider()
    result = process_document(
        _bordered_png(),
        "png",
        max_pages=5,
        provider=provider,
        profile="none",
        table_provider=_GridTableProvider(),  # pyright: ignore[reportArgumentType]
    )
    assert len(result.tables) == 1
    table = result.tables[0]
    assert table.source == "slanet"
    # Char pass split the border-straddling word across the structure border.
    assert provider.char_calls >= 1
    assert table.rows[0][0] == "25,00"
    assert table.rows[0][1] == "0.0Rs"
    table_blocks = [b for b in result.layout if b.type == "table"]
    assert len(table_blocks) == 1
    assert table_blocks[0].table_ref == table.id
    assert result.metadata.timings_ms.get("tables_ms", 0.0) > 0


def test_pipeline_ruling_fallback_when_structure_unavailable() -> None:
    from app.modules.ocr.service import process_document

    result = process_document(
        _bordered_png(),
        "png",
        max_pages=5,
        provider=_StubOcrProvider(),
        profile="none",
        table_provider=_FailingTableProvider(),  # pyright: ignore[reportArgumentType]
    )
    assert len(result.tables) == 1
    assert result.tables[0].source == "ruling"
    assert result.tables[0].rows  # grid present even if cell text sparse
