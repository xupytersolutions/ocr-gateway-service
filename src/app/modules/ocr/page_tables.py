from __future__ import annotations

from typing import Any

from app.config import settings
from app.modules.ocr.contract import OcrProvider, TableProvider
from app.modules.ocr.errors import TableUnavailableError
from app.modules.ocr.factory import get_table_provider
from app.modules.ocr.table_extract import extract_tables
from app.modules.ocr.types import OcrLine, RecTier, Table


def extract_page_tables(
    *,
    provider: OcrProvider,
    table_provider: TableProvider | None,
    best_arr: Any,
    lines: list[OcrLine],
    page: int,
    effective_hint: str | None,
    best_tier: RecTier,
) -> tuple[list[Table], list[int], float, list[str]]:
    if not (settings.tables_enabled and lines):
        return [], [], 0.0, []
    try:
        builder = table_provider or get_table_provider()
        return extract_tables(
            provider=provider,
            table_provider=builder,
            arr=best_arr,
            lines=lines,
            page=page,
            language_hint=effective_hint,
            rec_tier=best_tier,
        )
    except TableUnavailableError:
        return [], [], 0.0, []
