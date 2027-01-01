from __future__ import annotations

import time
from typing import Any

from app.config import settings
from app.modules.ocr.auto_language import resolve_auto_language
from app.modules.ocr.contract import OcrProvider, TableProvider
from app.modules.ocr.errors import TableUnavailableError
from app.modules.ocr.factory import get_table_provider
from app.modules.ocr.languages import is_auto_language, rec_language
from app.modules.ocr.layout import build_blocks, reading_order
from app.modules.ocr.preprocess import (
    decode_image,
    denoise_clahe,
    deskew,
    encode_png,
    estimate_skew_degrees,
    image_size,
    median_line_height,
    upscale,
)
from app.modules.ocr.table_extract import apply_table_blocks, extract_tables
from app.modules.ocr.types import (
    Attempt,
    LayoutBlock,
    OcrLine,
    PageResult,
    Profile,
    ProviderOptions,
    ProviderResult,
    RecTier,
    Table,
)


def _run_attempt(
    provider: OcrProvider,
    arr: Any,
    *,
    page: int,
    rung: str,
    language_hint: str | None,
    rec_tier: str = "small",
) -> tuple[ProviderResult, Attempt]:
    started = time.perf_counter()
    options = ProviderOptions(
        rec_tier=rec_tier,  # pyright: ignore[reportArgumentType]
        language_hint=language_hint,
        return_word_box=True,
    )
    result = provider.execute(encode_png(arr), options)
    attempt = Attempt(
        page=page,
        rung=rung,
        avg_score=result.avg_score,
        duration_ms=(time.perf_counter() - started) * 1000,
    )
    return result, attempt


def _select_best(
    provider: OcrProvider,
    arr: Any,
    *,
    page: int,
    effective_hint: str | None,
    profile: Profile,
    best: ProviderResult,
    best_attempt: Attempt,
) -> tuple[ProviderResult, Attempt, Any, RecTier, list[Attempt]]:
    attempts: list[Attempt] = []
    best_arr: Any = arr
    best_tier: RecTier = "small"
    threshold = settings.ocr_confidence_threshold
    angle = estimate_skew_degrees(arr) if profile == "auto" else 0.0
    needs_ladder = profile == "auto" and (
        abs(angle) >= settings.ocr_skew_threshold_degrees
        or best.avg_score < threshold
        or not best.lines
    )
    if not needs_ladder:
        return best, best_attempt, best_arr, best_tier, attempts

    current = arr
    rung_names: list[str] = []
    if abs(angle) >= settings.ocr_skew_threshold_degrees:
        current = deskew(current, angle)
        rung_names.append("deskew")
    current = denoise_clahe(current)
    rung_names.append("denoise_clahe")
    candidates: list[tuple[Any, str, str]] = [(current, "+".join(rung_names), "small")]
    if best.lines and median_line_height(best.lines) < 24:
        candidates.append((upscale(current), "+".join(rung_names) + "+upscale", "small"))
    for cand_arr, rung, tier in candidates:
        result, attempt = _run_attempt(
            provider, cand_arr, page=page, rung=rung, language_hint=effective_hint, rec_tier=tier
        )
        attempts.append(attempt)
        if result.avg_score > best.avg_score:
            best, best_attempt, best_arr = result, attempt, cand_arr
            best_tier = "medium" if tier == "medium" else "small"
    if best.avg_score < threshold and "medium" in provider.capabilities.rec_tiers:
        result, attempt = _run_attempt(
            provider,
            current,
            page=page,
            rung="medium_rec",
            language_hint=effective_hint,
            rec_tier="medium",
        )
        attempts.append(attempt)
        if result.avg_score > best.avg_score:
            best, best_attempt, best_arr, best_tier = result, attempt, current, "medium"
    elif best.avg_score < threshold:
        attempts.append(
            Attempt(
                page=page,
                rung="medium_rec",
                avg_score=best.avg_score,
                duration_ms=0.0,
                status="skipped",
            )
        )
    return best, best_attempt, best_arr, best_tier, attempts


def _mark_attempts(attempts: list[Attempt], selected: Attempt) -> None:
    selected.status = "selected"
    for attempt in attempts:
        if attempt is not selected and attempt.status == "selected":
            attempt.status = "rejected"


def _page_warnings(page: int, best: ProviderResult) -> list[str]:
    threshold = settings.ocr_confidence_threshold
    if not best.lines:
        return [f"page {page}: no text detected"]
    if best.avg_score < threshold:
        return [f"page {page}: low confidence ({best.avg_score:.2f}); result may be unreliable"]
    return []


def _extract_page_tables(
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
    requested_hint = language_hint
    effective_hint = (
        None
        if is_auto_language(language_hint)
        else rec_language(language_hint)
        if language_hint
        else None
    )

    best, raw_attempt = _run_attempt(
        provider, arr, page=page_index, rung="raw", language_hint=effective_hint
    )
    selected_attempt = raw_attempt
    detected_language: str | None = effective_hint
    extra_attempts: list[Attempt] = []
    if is_auto_language(requested_hint):
        detected_language, best_auto, auto_selected = resolve_auto_language(
            run_attempt=_run_attempt,
            provider=provider,
            arr=arr,
            page=page_index,
            current=best,
            current_attempt=raw_attempt,
            attempts=extra_attempts,
        )
        if best_auto is not best:
            best = best_auto
        selected_attempt = auto_selected
        effective_hint = detected_language

    best, selected_attempt, best_arr, best_tier, ladder_attempts = _select_best(
        provider,
        arr,
        page=page_index,
        effective_hint=effective_hint,
        profile=profile,
        best=best,
        best_attempt=selected_attempt,
    )
    attempts: list[Attempt] = [raw_attempt, *extra_attempts, *ladder_attempts]
    seen: set[int] = set()
    uniq: list[Attempt] = []
    for a in attempts:
        aid = id(a)
        if aid in seen:
            continue
        seen.add(aid)
        uniq.append(a)
    attempts = uniq
    _mark_attempts(attempts, selected_attempt)

    order = reading_order(best.lines)
    page_text = "\n".join(best.lines[i].text for i in order)
    blocks = build_blocks(best.lines, page_index)
    tables, consumed, tables_ms, table_warnings = _extract_page_tables(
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
