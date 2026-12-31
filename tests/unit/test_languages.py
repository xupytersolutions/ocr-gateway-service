import pytest

from app.modules.ocr.errors import UnsupportedLanguageError
from app.modules.ocr.languages import (
    KNOWN_LANGUAGES,
    normalize_language_hint,
    rec_language,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("  ", None),
        ("ar", "arabic"),
        ("AR", "arabic"),
        ("arabic", "arabic"),
        ("zh-CN", "ch"),
        ("chinese", "ch"),
        ("en", "en"),
        ("ja", "japan"),
        ("japanese", "japan"),
        ("ko", "korean"),
        ("ru", "cyrillic"),
        ("hi", "devanagari"),
        ("greek", "el"),
        ("ta", "ta"),
        ("th", "th"),
    ],
)
def test_normalize_aliases(raw: str | None, expected: str | None) -> None:
    assert normalize_language_hint(raw) == expected


def test_rec_language_defaults_to_ch() -> None:
    assert rec_language(None) == "ch"
    assert rec_language("ar") == "arabic"


def test_known_languages_contains_d5_set() -> None:
    for lang in (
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
    ):
        assert lang in KNOWN_LANGUAGES


def test_unknown_language_rejected() -> None:
    with pytest.raises(UnsupportedLanguageError) as exc:
        normalize_language_hint("klingon")
    assert exc.value.status_code == 400
    assert exc.value.code == "UNSUPPORTED_LANGUAGE"
