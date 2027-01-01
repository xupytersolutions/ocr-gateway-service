from __future__ import annotations

from types import MappingProxyType

from app.modules.ocr.errors import UnsupportedLanguageError

V5_REC_LANGUAGES = frozenset(
    {
        "arabic",
        "japan",
        "korean",
        "latin",
        "cyrillic",
        "devanagari",
        "el",
        "ta",
        "te",
        "th",
        "eslav",
        "en",
    }
)

DEFAULT_LANGUAGE = "ch"
AUTO_LANGUAGE = "auto"
KNOWN_LANGUAGES = V5_REC_LANGUAGES | {"ch", "multi"}

_ALIASES = MappingProxyType(
    {
        "ar": "arabic",
        "ara": "arabic",
        "arabic": "arabic",
        "zh": "ch",
        "zh-cn": "ch",
        "zh-hans": "ch",
        "cn": "ch",
        "chinese": "ch",
        "ch": "ch",
        "en": "en",
        "eng": "en",
        "english": "en",
        "ja": "japan",
        "jpn": "japan",
        "japanese": "japan",
        "japan": "japan",
        "ko": "korean",
        "kor": "korean",
        "korean": "korean",
        "ru": "cyrillic",
        "rus": "cyrillic",
        "cyrillic": "cyrillic",
        "hi": "devanagari",
        "hin": "devanagari",
        "devanagari": "devanagari",
        "el": "el",
        "ell": "el",
        "greek": "el",
        "ta": "ta",
        "tam": "ta",
        "tamil": "ta",
        "te": "te",
        "tel": "te",
        "telugu": "te",
        "th": "th",
        "tha": "th",
        "thai": "th",
        "eslav": "eslav",
        "latin": "latin",
        "la": "latin",
        "lat": "latin",
        "multi": "multi",
    }
)

# Bounded fallback candidates for auto-detect when pass-1 yields no readable text.
AUTO_FALLBACK_CANDIDATES: tuple[str, ...] = (
    "arabic",
    "ch",
    "en",
    "cyrillic",
    "devanagari",
    "japan",
    "korean",
    "latin",
    "el",
    "th",
)


def normalize_language_hint(raw: str | None) -> str | None:
    """Map a client language hint/code to a RapidOCR rec language key.

    Empty/None means the provider default (PP-OCRv6 Chinese/multi rec).
    ``auto`` enables script-based rec-model selection at processing time.
    Unknown hints fail at the API boundary with a typed 400.
    """
    if raw is None:
        return None
    hint = raw.strip().lower().replace("_", "-")
    if not hint:
        return None
    if hint == AUTO_LANGUAGE:
        return AUTO_LANGUAGE
    canonical = _ALIASES.get(hint) or _ALIASES.get(hint.replace("-", "_"))
    if canonical is None and hint in KNOWN_LANGUAGES:
        canonical = hint
    if canonical is None:
        raise UnsupportedLanguageError(raw)
    return canonical


def is_auto_language(hint: str | None) -> bool:
    return hint == AUTO_LANGUAGE


def rec_language(hint: str | None) -> str:
    """Language key passed to RapidOCR Rec config (default ch).

    ``auto`` resolves to default for pass-1; actual selection happens in service.
    """
    if hint is None or hint == AUTO_LANGUAGE:
        return DEFAULT_LANGUAGE
    return normalize_language_hint(hint) or DEFAULT_LANGUAGE


def is_v5_rec(language: str) -> bool:
    return language in V5_REC_LANGUAGES


def detect_script_language(text: str) -> str | None:
    """Infer a rec-model key from recognized text using Unicode script ranges.

    Returns None when no script is dominant enough to decide. CJK-only and Latin
    text map to the default/ch-compatible path (no rerun) because the default
    PP-OCRv6 model already handles them.
    """
    counts: dict[str, int] = {
        "arabic": 0,
        "cyrillic": 0,
        "devanagari": 0,
        "el": 0,
        "ta": 0,
        "te": 0,
        "th": 0,
        "kana": 0,
        "hangul": 0,
        "cjk": 0,
        "latin": 0,
    }
    for ch in text:
        name = _script_name(ord(ch))
        if name is not None:
            counts[name] += 1
    total = sum(counts.values())
    if total < 3:
        return None

    # Japanese: kana present (or kana mixed with CJK) -> japan model.
    if counts["kana"] > 0 and (counts["kana"] + counts["cjk"]) / total >= 0.35:
        return "japan"
    # Korean: hangul dominates.
    if counts["hangul"] / total >= 0.35:
        return "korean"

    script, count = max(
        ((k, v) for k, v in counts.items() if k not in {"kana", "hangul", "cjk", "latin"}),
        key=lambda item: item[1],
    )
    if count / total >= 0.45:
        return script

    # CJK-only / Latin / mixed Latin+CJK -> default model is fine.
    if (counts["cjk"] + counts["latin"]) / total >= 0.45:
        return DEFAULT_LANGUAGE
    return None


def _script_name(code: int) -> str | None:
    if 0x0600 <= code <= 0x06FF or 0x0750 <= code <= 0x077F or 0x08A0 <= code <= 0x08FF:
        return "arabic"
    if 0x0400 <= code <= 0x04FF:
        return "cyrillic"
    if 0x0900 <= code <= 0x097F:
        return "devanagari"
    if 0x0370 <= code <= 0x03FF:
        return "el"
    if 0x0B80 <= code <= 0x0BFF:
        return "ta"
    if 0x0C00 <= code <= 0x0C7F:
        return "te"
    if 0x0E00 <= code <= 0x0E7F:
        return "th"
    if 0xAC00 <= code <= 0xD7AF or 0x1100 <= code <= 0x11FF:
        return "hangul"
    if 0x3040 <= code <= 0x30FF:
        return "kana"
    if (0x4E00 <= code <= 0x9FFF) or (0x3400 <= code <= 0x4DBF):
        return "cjk"
    if (0x0041 <= code <= 0x024F) or (0x1E00 <= code <= 0x1EFF):
        return "latin"
    return None
