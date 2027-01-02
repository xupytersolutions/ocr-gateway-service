# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingParameterType=false, reportUnknownParameterType=false
from __future__ import annotations

import difflib
import os
from pathlib import Path

import pytest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "golden"

GT_GRID = [
    ["Description", "Qty", "Rate", "Amount"],
    ["OCR Gateway Service", "2", "Rs 25,000.00", "Rs 50,000.00"],
    ["Hosting (VPS, 12 mo)", "1", "Rs 18,400.00", "Rs 18,400.00"],
    ["Support hours", "10", "Rs 1,500.00", "Rs 15,000.00"],
]


def sim(text: str, ground_truth: str) -> float:
    normalized = " ".join(text.split())
    return difflib.SequenceMatcher(None, normalized, ground_truth).ratio()


def process(name: str, fmt: str, table_provider=None, language_hint: str | None = None):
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


def table_provider():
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


def exact_cells(table) -> int:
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


def process_table(name: str, fmt: str):
    provider = table_provider()
    process(name, fmt, table_provider=provider)
    return process(name, fmt, table_provider=provider)
