from __future__ import annotations

from typing import Any

from app.config import settings
from app.modules.ocr.attempts import mark_attempts, run_attempt, unique_attempts
from app.modules.ocr.auto_language import resolve_auto_language
from app.modules.ocr.contract import OcrProvider, TableProvider
from app.modules.ocr.ladder import select_best
from app.modules.ocr.languages import is_auto_language, rec_language
from app.modules.ocr.layout import build_blocks, reading_order
from app.modules.ocr.page_tables import extract_page_tables
from app.modules.ocr.preprocess import decode_image, image_size
from app.modules.ocr.table_extract import apply_table_blocks
from app.modules.ocr.types import Attempt, LayoutBlock, PageResult, Profile, ProviderResult, Table


def process_page(
    page_bytes: bytes,
    page_index: int,
    provider: OcrProvider,
    *,
    profile: Profile,
    language_hint: str | None,
    table_provider: TableProvider | None = None,
) -> tuple[PageResult, list[Attempt], list[str], list[LayoutBlock], list[Table], float, str | None]:
    arr = decode_image(page_bytes)
    width, height = image_size(arr)
    effective_hint = _initial_hint(language_hint)

    best, raw_attempt = run_attempt(
        provider, arr, page=page_index, rung="raw", language_hint=effective_hint
    )
    detected_language, best, selected_attempt, auto_attempts, effective_hint = _resolve_language(
        provider,
        arr,
        page=page_index,
        language_hint=language_hint,
        effective_hint=effective_hint,
        best=best,
        raw_attempt=raw_attempt,
    )

    best, selected_attempt, best_arr, best_tier, ladder_attempts = select_best(
        provider,
        arr,
        page=page_index,
        effective_hint=effective_hint,
        profile=profile,
        best=best,
        best_attempt=selected_attempt,
    )
    attempts = unique_attempts([raw_attempt, *auto_attempts, *ladder_attempts])
    mark_attempts(attempts, selected_attempt)

    order = reading_order(best.lines)
    page_text = "\n".join(best.lines[i].text for i in order)
    blocks = build_blocks(best.lines, page_index)
    tables, consumed, tables_ms, table_warnings = extract_page_tables(
        provider=provider,
        table_provider=table_provider,
        best_arr=best_arr,
        lines=best.lines,
        page=page_index,
        effective_hint=effective_hint,
        best_tier=best_tier,
    )
    warnings = _page_warnings(page_index, best) + table_warnings
    if tables:
        blocks = apply_table_blocks(blocks, tables, consumed, page_index)

    page_result = PageResult(
        page=page_index,
        width=width,
        height=height,
        text=page_text,
        lines=best.lines,
        avg_score=best.avg_score,
    )
    return page_result, attempts, warnings, blocks, tables, tables_ms, detected_language


def _initial_hint(language_hint: str | None) -> str | None:
    if is_auto_language(language_hint) or not language_hint:
        return None
    return rec_language(language_hint)


def _resolve_language(
    provider: OcrProvider,
    arr: Any,
    *,
    page: int,
    language_hint: str | None,
    effective_hint: str | None,
    best: ProviderResult,
    raw_attempt: Attempt,
) -> tuple[str | None, ProviderResult, Attempt, list[Attempt], str | None]:
    if not is_auto_language(language_hint):
        return effective_hint, best, raw_attempt, [], effective_hint

    auto_attempts: list[Attempt] = []
    detected_language, best_auto, selected = resolve_auto_language(
        run_attempt=run_attempt,
        provider=provider,
        arr=arr,
        page=page,
        current=best,
        current_attempt=raw_attempt,
        attempts=auto_attempts,
    )
    chosen = best_auto if best_auto is not best else best
    return detected_language, chosen, selected, auto_attempts, detected_language


def _page_warnings(page: int, best: ProviderResult) -> list[str]:
    threshold = settings.ocr_confidence_threshold
    if not best.lines:
        return [f"page {page}: no text detected"]
    if best.avg_score < threshold:
        return [f"page {page}: low confidence ({best.avg_score:.2f}); result may be unreliable"]
    return []
