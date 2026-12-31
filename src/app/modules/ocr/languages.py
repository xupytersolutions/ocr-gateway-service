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


def normalize_language_hint(raw: str | None) -> str | None:
    """Map a client language hint/code to a RapidOCR rec language key.

    Empty/None means the provider default (PP-OCRv6 Chinese/multi rec).
    Unknown hints fail at the API boundary with a typed 400.
    """
    if raw is None:
        return None
    hint = raw.strip().lower().replace("_", "-")
    if not hint:
        return None
    canonical = _ALIASES.get(hint) or _ALIASES.get(hint.replace("-", "_"))
    if canonical is None and hint in KNOWN_LANGUAGES:
        canonical = hint
    if canonical is None:
        raise UnsupportedLanguageError(raw)
    return canonical


def rec_language(hint: str | None) -> str:
    """Language key passed to RapidOCR Rec config (default ch)."""
    return normalize_language_hint(hint) or DEFAULT_LANGUAGE


def is_v5_rec(language: str) -> bool:
    return language in V5_REC_LANGUAGES
