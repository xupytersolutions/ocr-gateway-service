from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.config.constants import AUTO_FALLBACK_CANDIDATES
from app.modules.ocr.errors import ProviderExecutionError, ProviderUnavailableError
from app.modules.ocr.languages import (
    detect_script_language,
    rec_language,
)
from app.modules.ocr.types import Attempt, ProviderResult

RunAttempt = Callable[..., tuple[ProviderResult, Attempt]]
_MIN_CONFIDENCE = 0.45


def _score_result(result: ProviderResult) -> tuple[int, float]:
    return (len(result.lines), result.avg_score)


def _is_readable(result: ProviderResult) -> bool:
    return bool(result.lines) and result.avg_score >= _MIN_CONFIDENCE


def resolve_auto_language(
    *,
    run_attempt: RunAttempt,
    provider: Any,
    arr: Any,
    page: int,
    current: ProviderResult,
    current_attempt: Attempt,
    attempts: list[Attempt],
) -> tuple[str, ProviderResult, Attempt]:
    detected = detect_script_language(current.text)
    default_lang = rec_language(None)

    if detected and detected != default_lang:
        rerun = _try_run(
            run_attempt,
            provider,
            arr,
            page=page,
            rung="auto_detect_rerun",
            language_hint=detected,
            attempts=attempts,
        )
        if rerun is not None:
            rerun_result, rerun_attempt = rerun
            if _score_result(rerun_result) >= _score_result(current):
                return detected, rerun_result, rerun_attempt
        return default_lang, current, current_attempt

    if _is_readable(current):
        return detected or default_lang, current, current_attempt

    return _probe_candidates(
        run_attempt=run_attempt,
        provider=provider,
        arr=arr,
        page=page,
        default_lang=default_lang,
        best_result=current,
        best_attempt=current_attempt,
        attempts=attempts,
    )


def _try_run(
    run_attempt: RunAttempt,
    provider: Any,
    arr: Any,
    *,
    page: int,
    rung: str,
    language_hint: str,
    attempts: list[Attempt],
) -> tuple[ProviderResult, Attempt] | None:
    try:
        result_attempt = run_attempt(
            provider, arr, page=page, rung=rung, language_hint=language_hint
        )
    except (ProviderUnavailableError, ProviderExecutionError, OSError, RuntimeError):
        return None
    attempts.append(result_attempt[1])
    return result_attempt


def _probe_candidates(
    *,
    run_attempt: RunAttempt,
    provider: Any,
    arr: Any,
    page: int,
    default_lang: str,
    best_result: ProviderResult,
    best_attempt: Attempt,
    attempts: list[Attempt],
) -> tuple[str, ProviderResult, Attempt]:
    best_lang = default_lang
    for lang in AUTO_FALLBACK_CANDIDATES:
        if lang == best_lang:
            continue
        probe = _try_run(
            run_attempt,
            provider,
            arr,
            page=page,
            rung=f"auto_detect_probe:{lang}",
            language_hint=lang,
            attempts=attempts,
        )
        if probe is None:
            continue
        probe_result, probe_attempt = probe
        if _score_result(probe_result) > _score_result(best_result):
            best_lang, best_result, best_attempt = lang, probe_result, probe_attempt
            if _is_readable(probe_result):
                break
    return best_lang, best_result, best_attempt
