# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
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


def _process(name: str, fmt: str):
    from app.modules.ocr.factory import get_provider
    from app.modules.ocr.service import process_document

    data = (FIXTURES / name).read_bytes()
    return process_document(
        data, fmt, max_pages=20, provider=get_provider("rapidocr"), profile="auto"
    )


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


def test_worker_peak_rss_under_2gb() -> None:
    _process("invoice_table.png", "png")
    _process("invoice_degraded.jpg", "jpeg")
    peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    assert peak_mb < 2048, f"peak RSS {peak_mb} MB exceeds 2 GB budget"
