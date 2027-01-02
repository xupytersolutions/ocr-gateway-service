# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import numpy as np
import pytest

from app.infrastructure.ocr.tables.doclayout import decode_detections
from app.modules.ocr.table_regions import cluster_region
from app.modules.ocr.types import OcrLine
from tests.unit.table_fixtures import word


def test_cluster_region_finds_aligned_block() -> None:
    lines: list[OcrLine] = []
    for row in range(4):
        y = 100 + row * 60
        words = [
            word("A", 100, y, 200, y + 30),
            word("B", 400, y, 500, y + 30),
            word("C", 700, y, 800, y + 30),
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
                    word("Word", 100, y, 200, y + 25),
                    word("one", 400, y, 500, y + 25),
                    word("two", 700, y, 800, y + 25),
                ],
            )
        )
    assert cluster_region(lines) is None


def test_decode_detections_table_quad() -> None:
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
    assert len(regions) == 1
    assert regions[0].bbox == (78.0, 326.0, 1443.0, 589.0)
    assert regions[0].confidence == pytest.approx(0.99)


def test_decode_detections_xyxy_rows() -> None:
    rows = np.array([[21, 0.8, 10, 20, 210, 220]], dtype=float)
    regions = decode_detections(rows, 800, 600)
    assert len(regions) == 1
    assert regions[0].bbox == (10.0, 20.0, 210.0, 220.0)
