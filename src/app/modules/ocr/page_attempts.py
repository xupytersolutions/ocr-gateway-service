import time
from typing import Any

from app.config import settings
from app.modules.ocr.contract import OcrProvider
from app.modules.ocr.preprocess import (
    denoise_clahe,
    deskew,
    encode_png,
    median_line_height,
    upscale,
)
from app.modules.ocr.types import Attempt, ProviderOptions, ProviderResult, RecTier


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


def run_fallback_ladder(
    provider: OcrProvider,
    arr: Any,
    *,
    page_index: int,
    best: ProviderResult,
    best_attempt: Attempt,
    angle: float,
    threshold: float,
    language_hint: str | None,
    attempts: list[Attempt],
) -> tuple[ProviderResult, Attempt, Any, RecTier]:
    best_arr: Any = arr
    best_tier: RecTier = "small"
    current = arr
    rung_names: list[str] = []
    if abs(angle) >= settings.ocr_skew_threshold_degrees:
        current = deskew(current, angle)
        rung_names.append("deskew")
    current = denoise_clahe(current)
    rung_names.append("denoise_clahe")
    candidates: list[tuple[Any, str, str]] = [(current, "+".join(rung_names), "small")]
    if best.lines and median_line_height(best.lines) < 24:
        candidates.append((upscale(current), "+".join(rung_names) + "+upscale", "small"))
    for cand_arr, rung, tier in candidates:
        result, attempt = run_attempt(
            provider,
            cand_arr,
            page=page_index,
            rung=rung,
            language_hint=language_hint,
            rec_tier=tier,
        )
        attempts.append(attempt)
        if result.avg_score > best.avg_score:
            best, best_attempt, best_arr = result, attempt, cand_arr
            best_tier = "medium" if tier == "medium" else "small"
    if best.avg_score < threshold and "medium" in provider.capabilities.rec_tiers:
        result, attempt = run_attempt(
            provider,
            current,
            page=page_index,
            rung="medium_rec",
            language_hint=language_hint,
            rec_tier="medium",
        )
        attempts.append(attempt)
        if result.avg_score > best.avg_score:
            best, best_attempt, best_arr, best_tier = result, attempt, current, "medium"
    elif best.avg_score < threshold:
        attempts.append(
            Attempt(
                page=page_index,
                rung="medium_rec",
                avg_score=best.avg_score,
                duration_ms=0.0,
                status="skipped",
            )
        )
    return best, best_attempt, best_arr, best_tier
