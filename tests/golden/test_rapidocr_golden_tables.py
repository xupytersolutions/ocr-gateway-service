# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingParameterType=false, reportUnknownParameterType=false
from __future__ import annotations

import os

import pytest

from tests.golden.golden_support import exact_cells, process_table

pytestmark = pytest.mark.skipif(
    os.getenv("OCR_GOLDEN") != "1",
    reason="set OCR_GOLDEN=1 to run real RapidOCR golden tests",
)


def test_golden_invoice_table() -> None:
    result = process_table("invoice_table.png", "png")
    assert len(result.tables) == 1
    table = result.tables[0]
    assert table.source == "slanet"
    assert exact_cells(table) >= 14, table.rows
    assert result.metadata.timings_ms.get("tables_ms", 0.0) < 10_000
    blocks = [block for block in result.layout if block.type == "table"]
    assert len(blocks) == 1 and blocks[0].table_ref == table.id


def test_golden_invoice_table_borderless() -> None:
    result = process_table("invoice_borderless.png", "png")
    assert len(result.tables) == 1
    assert exact_cells(result.tables[0]) >= 12, result.tables[0].rows


def test_golden_invoice_table_degraded() -> None:
    result = process_table("invoice_degraded.jpg", "jpeg")
    assert len(result.tables) == 1
    assert exact_cells(result.tables[0]) >= 11, result.tables[0].rows


def test_golden_newspaper_has_no_tables() -> None:
    result = process_table("demo_official.png", "png")
    assert result.tables == []
