import time

from app.config import settings
from app.modules.ocr.contract import OcrProvider, TableProvider
from app.modules.ocr.ingest import rasterize_pdf
from app.modules.ocr.languages import is_auto_language
from app.modules.ocr.page import process_page
from app.modules.ocr.types import (
    Attempt,
    LayoutBlock,
    OcrMetadata,
    OcrResult,
    PageResult,
    Profile,
    Table,
)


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
    resolved_language: str | None = None
    hint_for_pages = language_hint
    for index, page_bytes in enumerate(page_images, start=1):
        (
            page_result,
            page_attempts,
            page_warnings,
            blocks,
            page_tables,
            page_tables_ms,
            detected_language,
        ) = process_page(
            page_bytes,
            index,
            provider,
            profile=profile,
            language_hint=hint_for_pages,
            table_provider=table_provider,
        )
        if resolved_language is None:
            resolved_language = detected_language
            if is_auto_language(language_hint) and detected_language:
                hint_for_pages = detected_language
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
        text="\n\n".join(page.text for page in pages if page.text),
        pages=pages,
        layout=layout,
        tables=tables,
        language_detected=resolved_language,
        warnings=warnings,
        metadata=OcrMetadata(
            provider=provider.name,
            model=provider.model_id,
            timings_ms=timings,
            attempts=attempts,
        ),
    )
