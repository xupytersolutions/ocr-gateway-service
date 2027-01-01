from __future__ import annotations

import time
from typing import Any

from app.modules.ocr.contract import OcrProvider
from app.modules.ocr.preprocess import encode_png
from app.modules.ocr.types import Attempt, ProviderOptions, ProviderResult


def run_attempt(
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


def mark_attempts(attempts: list[Attempt], selected: Attempt) -> None:
    selected.status = "selected"
    for attempt in attempts:
        if attempt is not selected and attempt.status == "selected":
            attempt.status = "rejected"


def unique_attempts(attempts: list[Attempt]) -> list[Attempt]:
    seen: set[int] = set()
    uniq: list[Attempt] = []
    for attempt in attempts:
        aid = id(attempt)
        if aid in seen:
            continue
        seen.add(aid)
        uniq.append(attempt)
    return uniq
