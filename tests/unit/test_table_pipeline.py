# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

from tests.unit.table_fixtures import StubOcrProvider
from tests.unit.table_pipeline_fixtures import (
    FailingTableProvider,
    GridTableProvider,
    bordered_png,
)


def test_pipeline_emits_table_and_layout_table_block() -> None:
    from app.modules.ocr.service import process_document

    provider = StubOcrProvider()
    result = process_document(
        bordered_png(),
        "png",
        max_pages=5,
        provider=provider,
        profile="none",
        table_provider=GridTableProvider(),  # pyright: ignore[reportArgumentType]
    )
    assert len(result.tables) == 1
    table = result.tables[0]
    assert table.source == "slanet"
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
        bordered_png(),
        "png",
        max_pages=5,
        provider=StubOcrProvider(),
        profile="none",
        table_provider=FailingTableProvider(),  # pyright: ignore[reportArgumentType]
    )
    assert len(result.tables) == 1
    assert result.tables[0].source == "ruling"
    assert result.tables[0].rows
