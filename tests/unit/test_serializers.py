# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false
from __future__ import annotations

from app.modules.ocr.serializers import project_lines, project_markdown, project_text


def _sample_result() -> dict[str, object]:
    return {
        "text": "ACME\nTotal Due: 100",
        "pages": [
            {
                "page": 1,
                "width": 1000,
                "height": 200,
                "text": "ACME\nTotal Due: 100",
                "avg_score": 0.99,
                "lines": [
                    {
                        "text": "ACME",
                        "score": 0.99,
                        "box": [[10, 10], [110, 10], [110, 30], [10, 30]],
                        "words": [],
                        "chars": [],
                    },
                    {
                        "text": "Total Due: 100",
                        "score": 0.98,
                        "box": [[700, 150], [950, 150], [950, 170], [700, 170]],
                        "words": [],
                        "chars": [],
                    },
                ],
            }
        ],
        "layout": [
            {
                "id": "p1-b0",
                "page": 1,
                "type": "text",
                "text": "ACME",
                "bbox": [[10, 10], [110, 10], [110, 30], [10, 30]],
                "confidence": 0.99,
                "line_indices": [0],
                "table_ref": None,
            },
            {
                "id": "p1-b1",
                "page": 1,
                "type": "text",
                "text": "Total Due: 100",
                "bbox": [[700, 150], [950, 150], [950, 170], [700, 170]],
                "confidence": 0.98,
                "line_indices": [1],
                "table_ref": None,
            },
        ],
        "tables": [],
        "language_detected": None,
        "warnings": [],
        "metadata": {"provider": "fake", "model": "fake", "timings_ms": {}, "attempts": []},
    }


def test_project_lines_flat_with_bbox() -> None:
    out = project_lines(_sample_result())
    assert out["format"] == "lines"
    assert out["page_count"] == 1
    assert out["lines"][0]["text"] == "ACME"
    assert out["lines"][0]["bbox"] == [10.0, 10.0, 110.0, 30.0]
    assert out["lines"][1]["index"] == 2


def test_project_markdown_preserves_line_breaks() -> None:
    out = project_markdown(_sample_result())
    assert out["format"] == "markdown"
    content = str(out["content"])
    assert "ACME" in content
    assert "Total Due: 100" in content
    # two blocks separated
    assert "\n\n" in content


def test_project_text_preserves_right_alignment() -> None:
    out = project_text(_sample_result())
    content = str(out["content"])
    lines = content.splitlines()
    assert len(lines) == 2
    # "ACME" starts near left, total starts much further right
    assert lines[0].lstrip().startswith("ACME")
    assert lines[1].index("Total") > lines[0].index("ACME") + 10


def test_project_markdown_renders_table() -> None:
    result = _sample_result()
    result["tables"] = [
        {
            "id": "p1-t1",
            "page": 1,
            "bbox": [],
            "rows": [["Item", "Qty"], ["Pen", "2"]],
            "cells": [],
            "source": "slanet",
            "confidence": 0.9,
        }
    ]
    result["layout"] = [
        {
            "id": "p1-t1",
            "page": 1,
            "type": "table",
            "text": "Item | Qty",
            "bbox": [],
            "confidence": 0.9,
            "line_indices": [],
            "table_ref": "p1-t1",
        }
    ]
    out = project_markdown(result)
    content = str(out["content"])
    assert "| Item | Qty |" in content
    assert "|---|---|" in content
    assert "| Pen | 2 |" in content
