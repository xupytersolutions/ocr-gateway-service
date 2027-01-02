# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""Table stage orchestration (D4): regions -> structure -> assignment.

Runs on the *selected* preprocessing rung image, so deskewed pages reach
the table stage deskewed. Structure failures degrade to ruling-line cells;
when neither works the region is dropped (words stay in layout).
"""

import time
from typing import Any

from app.config import settings
from app.modules.ocr.contract import BBox, CellBox, OcrProvider, TableProvider, TableRegion
from app.modules.ocr.errors import TableUnavailableError
from app.modules.ocr.layout import bbox_of
from app.modules.ocr.preprocess import encode_png
from app.modules.ocr.table_regions import cluster_region, crop_region, ruling_cells_in, ruling_grid
from app.modules.ocr.tables import assign_words, collect_chars, collect_words, word_straddles_cells
from app.modules.ocr.types import (
    LayoutBlock,
    OcrLine,
    ProviderOptions,
    RecTier,
    Table,
    TableCell,
)


def _char_boxes(
    provider: OcrProvider,
    crop_bytes: bytes,
    *,
    language_hint: str | None,
    rec_tier: RecTier,
) -> list[Any]:
    options = ProviderOptions(
        rec_tier=rec_tier,
        language_hint=language_hint,
        return_word_box=True,
        return_single_char_box=True,
    )
    result = provider.execute(crop_bytes, options)
    chars: list[Any] = []
    for line in result.lines:
        chars.extend(line.chars or line.words)
    return chars


def _consume_region_lines(lines: list[OcrLine], bbox: BBox, consumed: list[int]) -> None:
    for index, line in enumerate(lines):
        if not line.box:
            continue
        xs = [point[0] for point in line.box]
        ys = [point[1] for point in line.box]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        if bbox[0] - 2 <= cx <= bbox[2] + 2 and bbox[1] - 2 <= cy <= bbox[3] + 2:
            if index not in consumed:
                consumed.append(index)


def extract_tables(
    *,
    provider: OcrProvider,
    table_provider: TableProvider,
    arr: Any,
    lines: list[OcrLine],
    page: int,
    language_hint: str | None = None,
    rec_tier: RecTier = "small",
) -> tuple[list[Table], list[int], float, list[str]]:
    started = time.perf_counter()
    warnings: list[str] = []
    image_bytes = encode_png(arr)
    try:
        regions = table_provider.detect_regions(image_bytes)
    except TableUnavailableError:
        regions = []
    grid = ruling_grid(arr)
    if not regions and grid is not None:
        xs, ys = grid
        regions = [TableRegion(bbox=(xs[0], ys[0], xs[-1], ys[-1]), confidence=0.5, label="ruling")]
    if not regions:
        cluster = cluster_region(lines)
        if cluster is not None:
            regions = [TableRegion(bbox=cluster, confidence=0.5, label="word-cluster")]
    tables: list[Table] = []
    consumed: list[int] = []
    for region in regions[: settings.table_max_regions]:
        elapsed = time.perf_counter() - started
        if elapsed > settings.table_stage_budget_seconds:
            warnings.append(f"page {page}: table stage budget exceeded; remaining regions skipped")
            break
        crop = crop_region(arr, region.bbox)
        if crop is None:
            continue
        crop_bytes = encode_png(crop)
        cells: list[CellBox] | None = None
        source = "slanet"
        try:
            cells = table_provider.structure(crop_bytes)
        except TableUnavailableError:
            cells = None
        if not cells and grid is not None:
            cells = ruling_cells_in(grid, region.bbox)
            source = "ruling"
        if not cells:
            continue
        words = collect_words(lines, region.bbox)
        if not words:
            continue
        chars: list[Any] | None = None
        if provider.capabilities.char_box and any(
            word_straddles_cells(word, cells) for word in words
        ):
            try:
                chars = _char_boxes(
                    provider, crop_bytes, language_hint=language_hint, rec_tier=rec_tier
                )
            except Exception:
                chars = None
        if chars is None:
            full_chars = collect_chars(lines, region.bbox)
            chars = full_chars or None
        texts, scores = assign_words(cells, words, chars)
        if not any(text.strip() for text in texts):
            continue
        table = build_table(
            table_id=f"p{page}-t{len(tables) + 1}",
            page=page,
            region=region.bbox,
            cells=cells,
            texts=texts,
            scores=scores,
            source=source,
        )
        tables.append(table)
        _consume_region_lines(lines, region.bbox, consumed)
    duration_ms = (time.perf_counter() - started) * 1000
    return tables, consumed, duration_ms, warnings


def build_table(
    *,
    table_id: str,
    page: int,
    region: BBox,
    cells: list[CellBox],
    texts: list[str],
    scores: list[float],
    source: str,
) -> Table:
    nrows = max((cell.row + cell.row_span for cell in cells), default=0)
    ncols = max((cell.col + cell.col_span for cell in cells), default=0)
    rows: list[list[str]] = [["" for _ in range(ncols)] for _ in range(nrows)]
    out_cells: list[TableCell] = []
    for index, cell in enumerate(cells):
        text = texts[index] if index < len(texts) else ""
        score = scores[index] if index < len(scores) else 0.0
        if 0 <= cell.row < nrows and 0 <= cell.col < ncols:
            rows[cell.row][cell.col] = text
        x0, y0, x1, y1 = cell.bbox
        out_cells.append(
            TableCell(
                row=cell.row,
                col=cell.col,
                row_span=cell.row_span,
                col_span=cell.col_span,
                text=text,
                bbox=[
                    [region[0] + x0, region[1] + y0],
                    [region[0] + x1, region[1] + y0],
                    [region[0] + x1, region[1] + y1],
                    [region[0] + x0, region[1] + y1],
                ],
                confidence=round(score, 4),
            )
        )
    filled = [s for s, t in zip(scores, texts, strict=False) if t]
    confidence = round(sum(filled) / len(filled), 4) if filled else 0.0
    return Table(
        id=table_id,
        page=page,
        bbox=[
            [region[0], region[1]],
            [region[2], region[1]],
            [region[2], region[3]],
            [region[0], region[3]],
        ],
        rows=rows,
        cells=out_cells,
        source=source,  # pyright: ignore[reportArgumentType]
        confidence=confidence,
    )


def apply_table_blocks(
    blocks: list[LayoutBlock],
    tables: list[Table],
    consumed: list[int],
    page: int,
) -> list[LayoutBlock]:
    kept: list[LayoutBlock] = []
    insert_at: int | None = None
    regions = [bbox_of(table.bbox) for table in tables]
    for block in blocks:
        x0, y0, x1, y1 = bbox_of(block.bbox)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        inside = any(
            rx0 - 4 <= cx <= rx1 + 4 and ry0 - 4 <= cy <= ry1 + 4 for rx0, ry0, rx1, ry1 in regions
        )
        if inside:
            if insert_at is None:
                insert_at = len(kept)
            continue
        kept.append(block)
    offset = insert_at if insert_at is not None else len(kept)
    for table in tables:
        text = "\n".join(" | ".join(row) for row in table.rows if any(cell.strip() for cell in row))
        kept.insert(
            offset,
            LayoutBlock(
                id=table.id,
                page=page,
                type="table",
                text=text,
                bbox=table.bbox,
                confidence=table.confidence,
                line_indices=list(consumed),
                table_ref=table.id,
            ),
        )
        offset += 1
    return kept
