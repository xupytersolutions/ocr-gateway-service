import time
from typing import Any

from app.config import settings
from app.modules.ocr.contract import OcrProvider, TableProvider
from app.modules.ocr.errors import TableUnavailableError
from app.modules.ocr.factory import get_table_provider
from app.modules.ocr.ingest import rasterize_pdf
from app.modules.ocr.layout import build_blocks, reading_order
from app.modules.ocr.page_attempts import run_attempt, run_fallback_ladder
from app.modules.ocr.preprocess import decode_image, estimate_skew_degrees, image_size
from app.modules.ocr.table_extract import apply_table_blocks, extract_tables
from app.modules.ocr.types import (
    Attempt,
    LayoutBlock,
    OcrMetadata,
    OcrResult,
    PageResult,
    Profile,
    ProviderResult,
    RecTier,
    Table,
)


def _build_page_tables(
    provider: OcrProvider,
    best: ProviderResult,
    best_arr: Any,
    page_index: int,
    *,
    blocks: list[LayoutBlock],
    warnings: list[str],
    best_tier: RecTier,
    language_hint: str | None,
    table_provider: TableProvider | None,
) -> tuple[list[LayoutBlock], list[Table], float]:
    tables: list[Table] = []
    consumed: list[int] = []
    tables_ms = 0.0
    if settings.tables_enabled and best.lines:
        try:
            builder = table_provider or get_table_provider()
            tables, consumed, tables_ms, table_warnings = extract_tables(
                provider=provider,
                table_provider=builder,
                arr=best_arr,
                lines=best.lines,
                page=page_index,
                language_hint=language_hint,
                rec_tier=best_tier,
            )
            warnings.extend(table_warnings)
        except TableUnavailableError:
            tables = []
        if tables:
            blocks = apply_table_blocks(blocks, tables, consumed, page_index)
    return blocks, tables, tables_ms


def _process_page(
    page_bytes: bytes,
    page_index: int,
    provider: OcrProvider,
    *,
    profile: Profile,
    language_hint: str | None,
    table_provider: TableProvider | None = None,
) -> tuple[PageResult, list[Attempt], list[str], list[LayoutBlock], list[Table], float]:
    arr = decode_image(page_bytes)
    width, height = image_size(arr)
    threshold = settings.ocr_confidence_threshold
    angle = estimate_skew_degrees(arr) if profile == "auto" else 0.0

    attempts: list[Attempt] = []
    best, best_attempt = run_attempt(
        provider, arr, page=page_index, rung="raw", language_hint=language_hint
    )
    attempts.append(best_attempt)
    best_arr: Any = arr
    best_tier: RecTier = "small"

    needs_ladder = profile == "auto" and (
        abs(angle) >= settings.ocr_skew_threshold_degrees
        or best.avg_score < threshold
        or not best.lines
    )
    if needs_ladder:
        best, best_attempt, best_arr, best_tier = run_fallback_ladder(
            provider,
            arr,
            page_index=page_index,
            best=best,
            best_attempt=best_attempt,
            angle=angle,
            threshold=threshold,
            language_hint=language_hint,
            attempts=attempts,
        )
    best_attempt.status = "selected"
    for attempt in attempts:
        if attempt is not best_attempt and attempt.status == "selected":
            attempt.status = "rejected"

    warnings: list[str] = []
    if not best.lines:
        warnings.append(f"page {page_index}: no text detected")
    elif best.avg_score < threshold:
        warnings.append(
            f"page {page_index}: low confidence ({best.avg_score:.2f}); result may be unreliable"
        )
    order = reading_order(best.lines)
    page_text = "\n".join(best.lines[i].text for i in order)
    blocks = build_blocks(best.lines, page_index)
    blocks, tables, tables_ms = _build_page_tables(
        provider,
        best,
        best_arr,
        page_index,
        blocks=blocks,
        warnings=warnings,
        best_tier=best_tier,
        language_hint=language_hint,
        table_provider=table_provider,
    )
    page_result = PageResult(
        page=page_index,
        width=width,
        height=height,
        text=page_text,
        lines=best.lines,
        avg_score=best.avg_score,
    )
    return page_result, attempts, warnings, blocks, tables, tables_ms


def process_document(
    data: bytes,
    fmt: str,
    *,
    max_pages: int,
    provider: OcrProvider,
    profile: Profile = "auto",
    language_hint: str | None = None,
    table_provider: TableProvider | None = None,
) -> OcrResult:
    started = time.perf_counter()
    if fmt == "pdf":
        page_images = rasterize_pdf(data, dpi=settings.pdf_dpi, max_pages=max_pages)
    else:
        page_images = [data]
    pages: list[PageResult] = []
    layout: list[LayoutBlock] = []
    tables: list[Table] = []
    warnings: list[str] = []
    attempts: list[Attempt] = []
    tables_ms_total = 0.0
    for index, page_bytes in enumerate(page_images, start=1):
        page_result, page_attempts, page_warnings, blocks, page_tables, page_tables_ms = (
            _process_page(
                page_bytes,
                index,
                provider,
                profile=profile,
                language_hint=language_hint,
                table_provider=table_provider,
            )
        )
        pages.append(page_result)
        attempts.extend(page_attempts)
        warnings.extend(page_warnings)
        layout.extend(blocks)
        tables.extend(page_tables)
        tables_ms_total += page_tables_ms
    timings: dict[str, float] = {"total_ms": (time.perf_counter() - started) * 1000}
    if tables_ms_total:
        timings["tables_ms"] = tables_ms_total
    return OcrResult(
        text="\n".join(page.text for page in pages if page.text),
        pages=pages,
        layout=layout,
        tables=tables,
        language_detected=language_hint,
        warnings=warnings,
        metadata=OcrMetadata(
            provider=provider.name,
            model=provider.model_id,
            timings_ms=timings,
            attempts=attempts,
        ),
    )
