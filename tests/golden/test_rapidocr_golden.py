# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingParameterType=false, reportUnknownParameterType=false
from __future__ import annotations

import os
import resource

import pytest

from tests.golden.golden_support import FIXTURES, process, sim

pytestmark = pytest.mark.skipif(
    os.getenv("OCR_GOLDEN") != "1",
    reason="set OCR_GOLDEN=1 to run real RapidOCR golden tests",
)


def test_golden_invoice() -> None:
    result = process("invoice_table.png", "png")
    ground_truth = (FIXTURES / "invoice.txt").read_text(encoding="utf-8")
    assert sim(result.text, ground_truth) >= 0.99


def test_golden_newspaper() -> None:
    result = process("demo_official.png", "png")
    reference_lines = (FIXTURES / "demo_reference.txt").read_text(encoding="utf-8").splitlines()
    lines = [line.text for page in result.pages for line in page.lines]
    assert len(lines) >= 143
    assert sim(" ".join(lines), " ".join(reference_lines)) >= 0.98


def test_golden_degraded_invoice() -> None:
    result = process("invoice_degraded.jpg", "jpeg")
    ground_truth = (FIXTURES / "invoice.txt").read_text(encoding="utf-8")
    assert sim(result.text, ground_truth) >= 0.98


def test_golden_arabic_language_routing() -> None:
    result = process("arabic_newspaper.jpg", "jpeg", language_hint="arabic")
    lines = [line for page in result.pages for line in page.lines if line.text.strip()]
    assert len(lines) > 0
    arabic_chars = sum(1 for line in lines for ch in line.text if "\u0600" <= ch <= "\u06ff")
    assert arabic_chars > 0


def test_worker_peak_rss_under_2gb() -> None:
    process("invoice_table.png", "png")
    process("invoice_degraded.jpg", "jpeg")
    peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    assert peak_mb < 2048, f"peak RSS {peak_mb} MB exceeds 2 GB budget"
