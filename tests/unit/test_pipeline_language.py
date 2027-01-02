# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

from tests.unit.language_fakes import LanguageAwareProvider
from tests.unit.pipeline_fakes import LatinProvider, png_with_lines


def test_auto_language_falls_back_to_arabic_on_empty_default() -> None:
    from app.modules.ocr.service import process_document

    provider = LanguageAwareProvider()
    result = process_document(
        png_with_lines(0.0),
        "png",
        max_pages=5,
        provider=provider,
        profile="none",
        language_hint="auto",
    )
    assert "مرحبا" in result.text
    assert result.language_detected == "arabic"
    assert "arabic" in provider.calls
    assert any(a.rung.startswith("auto_detect_probe:") for a in result.metadata.attempts)


def test_auto_language_keeps_default_for_latin_no_rerun() -> None:
    from app.modules.ocr.service import process_document

    provider = LatinProvider()
    result = process_document(
        png_with_lines(0.0),
        "png",
        max_pages=5,
        provider=provider,
        profile="none",
        language_hint="auto",
    )
    assert result.text == "Hello invoice total 100"
    assert result.language_detected == "ch"
    assert provider.calls == [None]


def test_explicit_language_hint_preserved() -> None:
    from app.modules.ocr.service import process_document

    provider = LatinProvider()
    result = process_document(
        png_with_lines(0.0),
        "png",
        max_pages=5,
        provider=provider,
        profile="none",
        language_hint="ar",
    )
    assert result.language_detected == "arabic"
    assert provider.calls == ["arabic"]
