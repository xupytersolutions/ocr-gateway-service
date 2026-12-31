from __future__ import annotations

from typing import Any, cast

from app.modules.ocr.serializers.layout_text import project_text
from app.modules.ocr.serializers.lines import project_lines
from app.modules.ocr.serializers.markdown import project_markdown
from app.modules.ocr.serializers.types import JsonDict


def project_result(result: JsonDict | None, fmt: str) -> JsonDict | None:
    if result is None:
        return None
    if fmt == "full":
        return result
    if fmt == "lines":
        return project_lines(result)
    if fmt == "markdown":
        return project_markdown(result)
    if fmt == "text":
        return project_text(result)
    return result


def project_result_model(result: Any, fmt: str) -> JsonDict | None:
    if result is None:
        return None
    dumped = cast(JsonDict, result.model_dump())
    return project_result(dumped, fmt)


__all__ = [
    "project_lines",
    "project_markdown",
    "project_result",
    "project_result_model",
    "project_text",
]
