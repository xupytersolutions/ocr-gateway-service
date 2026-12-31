# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingParameterType=false, reportUnknownParameterType=false
from __future__ import annotations

import difflib
import os
import resource
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("OCR_GOLDEN") != "1",
    reason="set OCR_GOLDEN=1 to run real RapidOCR golden tests",
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "golden"


def _sim(text: str, ground_truth: str) -> float:
    normalized = " ".join(text.split())
    return difflib.SequenceMatcher(None, normalized, ground_truth).ratio()


def _process(name: str, fmt: str, table_provider=None, language_hint: str | None = None):
    from app.modules.ocr.factory import get_provider
    from app.modules.ocr.service import process_document

    data = (FIXTURES / name).read_bytes()
    return process_document(
        data,
        fmt,
        max_pages=20,
        provider=get_provider("rapidocr"),
        profile="auto",
        language_hint=language_hint,
        table_provider=table_provider,
    )


GT_GRID = [
    ["Description", "Qty", "Rate", "Amount"],
    ["OCR Gateway Service", "2", "Rs 25,000.00", "Rs 50,000.00"],
    ["Hosting (VPS, 12 mo)", "1", "Rs 18,400.00", "Rs 18,400.00"],
    ["Support hours", "10", "Rs 1,500.00", "Rs 15,000.00"],
]


def _table_provider():
    from app.config import settings
    from app.infrastructure.ocr.tables.default import DefaultTableProvider

    candidates = [
        os.getenv("DOCLAYOUT_MODEL_PATH", ""),
        str(Path.home() / "rapid-bench/models/PP-DocLayoutV4_onnx/inference.onnx"),
        "/models/PP-DocLayoutV4_onnx/inference.onnx",
    ]
    path = next((c for c in candidates if c and Path(c).is_file()), None)
    if path is None:
        pytest.skip("PP-DocLayoutV4 ONNX not available (set DOCLAYOUT_MODEL_PATH)")
    settings.doclayout_model_path = path
    return DefaultTableProvider()


def _exact_cells(table) -> int:
    correct = 0
    for row_no, gt_row in enumerate(GT_GRID):
        if row_no >= len(table.rows):
            break
        for col_no, gt in enumerate(gt_row):
            if col_no >= len(table.rows[row_no]):
                break
            if " ".join(table.rows[row_no][col_no].split()) == gt:
                correct += 1
    return correct


def _process_table(name: str, fmt: str):
    # Warm run loads DocLayout/SLANet sessions; timed run measures the stage.
    provider = _table_provider()
    _process(name, fmt, table_provider=provider)
    return _process(name, fmt, table_provider=provider)


def test_golden_invoice() -> None:
    result = _process("invoice_table.png", "png")
    ground_truth = (FIXTURES / "invoice.txt").read_text(encoding="utf-8")
    assert _sim(result.text, ground_truth) >= 0.99


def test_golden_newspaper() -> None:
    result = _process("demo_official.png", "png")
    reference_lines = (FIXTURES / "demo_reference.txt").read_text(encoding="utf-8").splitlines()
    lines = [line.text for page in result.pages for line in page.lines]
    assert len(lines) >= 143
    # Benchmark metric: provider-order joined text vs reference. Canonical
    # result.text is reading-ordered (covered by layout unit tests).
    assert _sim(" ".join(lines), " ".join(reference_lines)) >= 0.98


def test_golden_degraded_invoice() -> None:
    result = _process("invoice_degraded.jpg", "jpeg")
    ground_truth = (FIXTURES / "invoice.txt").read_text(encoding="utf-8")
    assert _sim(result.text, ground_truth) >= 0.98


def test_golden_invoice_table() -> None:
    result = _process_table("invoice_table.png", "png")
    assert len(result.tables) == 1
    table = result.tables[0]
    assert table.source == "slanet"
    assert _exact_cells(table) >= 14, table.rows
    assert result.metadata.timings_ms.get("tables_ms", 0.0) < 10_000
    blocks = [block for block in result.layout if block.type == "table"]
    assert len(blocks) == 1 and blocks[0].table_ref == table.id


def test_golden_invoice_table_borderless() -> None:
    result = _process_table("invoice_borderless.png", "png")
    assert len(result.tables) == 1
    assert _exact_cells(result.tables[0]) >= 12, result.tables[0].rows


def test_golden_invoice_table_degraded() -> None:
    result = _process_table("invoice_degraded.jpg", "jpeg")
    assert len(result.tables) == 1
    # Measured 12/16 on the reference machine; deskew rung feeds the stage.
    assert _exact_cells(result.tables[0]) >= 11, result.tables[0].rows


def test_golden_newspaper_has_no_tables() -> None:
    result = _process_table("demo_official.png", "png")
    assert result.tables == []


def test_golden_arabic_language_routing() -> None:
    result = _process("arabic_newspaper.jpg", "jpeg", language_hint="arabic")
    lines = [line for page in result.pages for line in page.lines if line.text.strip()]
    assert len(lines) > 0
    arabic_chars = sum(1 for line in lines for ch in line.text if "\u0600" <= ch <= "\u06ff")
    assert arabic_chars > 0


def test_worker_peak_rss_under_2gb() -> None:
    _process("invoice_table.png", "png")
    _process("invoice_degraded.jpg", "jpeg")
    peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    assert peak_mb < 2048, f"peak RSS {peak_mb} MB exceeds 2 GB budget"
