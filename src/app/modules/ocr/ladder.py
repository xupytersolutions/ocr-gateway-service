from __future__ import annotations

from typing import Any

from app.config import settings
from app.modules.ocr.attempts import run_attempt
from app.modules.ocr.contract import OcrProvider
from app.modules.ocr.preprocess import (
    denoise_clahe,
    deskew,
    estimate_skew_degrees,
    median_line_height,
    upscale,
)
from app.modules.ocr.types import Attempt, ProviderResult, RecTier


def select_best(
    provider: OcrProvider,
    arr: Any,
    *,
    page: int,
    effective_hint: str | None,
    profile: str,
    best: ProviderResult,
    best_attempt: Attempt,
) -> tuple[ProviderResult, Attempt, Any, RecTier, list[Attempt]]:
    attempts: list[Attempt] = []
    best_arr: Any = arr
    best_tier: RecTier = "small"
    if not _needs_ladder(arr, profile, best):
        return best, best_attempt, best_arr, best_tier, attempts

    current, rung_names = _preprocess(arr)
    candidates: list[tuple[Any, str, str]] = [(current, "+".join(rung_names), "small")]
    if best.lines and median_line_height(best.lines) < 24:
        candidates.append((upscale(current), "+".join(rung_names) + "+upscale", "small"))

    for cand_arr, rung, tier in candidates:
        result, attempt = run_attempt(
            provider, cand_arr, page=page, rung=rung, language_hint=effective_hint, rec_tier=tier
        )
        attempts.append(attempt)
        if result.avg_score > best.avg_score:
            best, best_attempt, best_arr = result, attempt, cand_arr
            best_tier = "medium" if tier == "medium" else "small"

    best, best_attempt, best_arr, best_tier = _maybe_medium(
        provider,
        current,
        page=page,
        effective_hint=effective_hint,
        best=best,
        best_attempt=best_attempt,
        best_arr=best_arr,
        best_tier=best_tier,
        attempts=attempts,
    )
    return best, best_attempt, best_arr, best_tier, attempts


def _needs_ladder(arr: Any, profile: str, best: ProviderResult) -> bool:
    if profile != "auto":
        return False
    angle = estimate_skew_degrees(arr)
    threshold = settings.ocr_confidence_threshold
    return (
        abs(angle) >= settings.ocr_skew_threshold_degrees
        or best.avg_score < threshold
        or not best.lines
    )


def _preprocess(arr: Any) -> tuple[Any, list[str]]:
    current = arr
    rung_names: list[str] = []
    angle = estimate_skew_degrees(arr)
    if abs(angle) >= settings.ocr_skew_threshold_degrees:
        current = deskew(current, angle)
        rung_names.append("deskew")
    current = denoise_clahe(current)
    rung_names.append("denoise_clahe")
    return current, rung_names


def _maybe_medium(
    provider: OcrProvider,
    current: Any,
    *,
    page: int,
    effective_hint: str | None,
    best: ProviderResult,
    best_attempt: Attempt,
    best_arr: Any,
    best_tier: RecTier,
    attempts: list[Attempt],
) -> tuple[ProviderResult, Attempt, Any, RecTier]:
    threshold = settings.ocr_confidence_threshold
    if best.avg_score < threshold and "medium" in provider.capabilities.rec_tiers:
        result, attempt = run_attempt(
            provider,
            current,
            page=page,
            rung="medium_rec",
            language_hint=effective_hint,
            rec_tier="medium",
        )
        attempts.append(attempt)
        if result.avg_score > best.avg_score:
            return result, attempt, current, "medium"
    elif best.avg_score < threshold:
        attempts.append(
            Attempt(
                page=page,
                rung="medium_rec",
                avg_score=best.avg_score,
                duration_ms=0.0,
                status="skipped",
            )
        )
    return best, best_attempt, best_arr, best_tier
