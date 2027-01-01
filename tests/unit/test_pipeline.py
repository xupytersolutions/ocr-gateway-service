# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import numpy as np
import pytest

from app.modules.ocr.errors import InvalidDocumentError, UnknownProviderError
from app.modules.ocr.factory import get_provider
from app.modules.ocr.preprocess import (
    decode_image,
    deskew,
    encode_png,
    estimate_skew_degrees,
)
from app.modules.ocr.types import OcrLine, ProviderOptions, ProviderResult


def _png_with_lines(angle: float) -> bytes:
    import cv2

    img = np.full((400, 800, 3), 255, dtype=np.uint8)
    for y in (80, 160, 240, 320):
        cv2.line(img, (40, y), (760, y), (0, 0, 0), 3)
    if angle != 0.0:
        matrix = cv2.getRotationMatrix2D((400, 200), angle, 1.0)
        img = cv2.warpAffine(img, matrix, (800, 400), borderValue=(255, 255, 255))
    return encode_png(img)


def test_estimate_skew_detects_rotation() -> None:
    arr = decode_image(_png_with_lines(3.0))
    angle = estimate_skew_degrees(arr)
    assert abs(angle) > 1.0
    corrected = estimate_skew_degrees(deskew(arr, angle))
    assert abs(corrected) < abs(angle)


def test_estimate_skew_zero_for_level_image() -> None:
    arr = decode_image(_png_with_lines(0.0))
    assert abs(estimate_skew_degrees(arr)) < 1.0


def test_decode_rejects_garbage() -> None:
    with pytest.raises(InvalidDocumentError):
        decode_image(b"not an image")


class _EscalatingProvider:
    name = "stub"
    model_id = "stub-1"

    def __init__(self) -> None:
        from app.modules.ocr.contract import Capabilities

        self.capabilities = Capabilities(
            word_box=True, char_box=False, rec_tiers=("small",), languages=("ch",)
        )
        self.calls = 0

    def health_check(self) -> bool:
        return True

    def execute(self, image_bytes: bytes, options: ProviderOptions) -> ProviderResult:
        self.calls += 1
        score = 0.99 if self.calls > 1 else 0.5
        text = "ESCALATED" if self.calls > 1 else "RAW"
        return ProviderResult(
            lines=[
                OcrLine(
                    text=text,
                    score=score,
                    box=[[0.0, 0.0], [800.0, 0.0], [800.0, 40.0], [0.0, 40.0]],
                )
            ],
            elapsed_ms=1.0,
        )


def test_pipeline_ladder_escalates_on_low_confidence() -> None:
    from app.modules.ocr.service import process_document

    provider = _EscalatingProvider()
    result = process_document(
        _png_with_lines(0.0), "png", max_pages=5, provider=provider, profile="auto"
    )
    assert provider.calls >= 2
    assert "ESCALATED" in result.text
    assert any(a.status == "selected" and a.rung != "raw" for a in result.metadata.attempts)
    assert result.layout


def test_pipeline_profile_none_skips_ladder() -> None:
    from app.modules.ocr.service import process_document

    provider = _EscalatingProvider()
    result = process_document(
        _png_with_lines(0.0), "png", max_pages=5, provider=provider, profile="none"
    )
    assert provider.calls == 1
    assert result.text == "RAW"
    assert len(result.metadata.attempts) == 1
    assert any("low confidence" in w for w in result.warnings)


def test_factory_unknown_provider_raises() -> None:
    with pytest.raises(UnknownProviderError):
        get_provider("does-not-exist")


def test_factory_fake() -> None:
    provider = get_provider("fake")
    assert provider.name == "fake"
    assert provider.health_check() is True
    result = provider.execute(b"x", ProviderOptions())
    assert result.text == "FAKE OCR TEXT"


class _LanguageAwareProvider:
    name = "stub"
    model_id = "stub-1"

    def __init__(self) -> None:
        from app.modules.ocr.contract import Capabilities

        self.capabilities = Capabilities(
            word_box=True, char_box=False, rec_tiers=("small",), languages=("ch", "arabic", "en")
        )
        self.calls: list[str | None] = []

    def health_check(self) -> bool:
        return True

    def execute(self, image_bytes: bytes, options: ProviderOptions) -> ProviderResult:
        self.calls.append(options.language_hint)
        # Arabic rec reads Arabic; default rec returns nothing.
        if options.language_hint == "arabic":
            return ProviderResult(
                lines=[
                    OcrLine(
                        text="مرحبا بالعالم",
                        score=0.95,
                        box=[[0.0, 0.0], [100.0, 0.0], [100.0, 20.0], [0.0, 20.0]],
                    )
                ],
                elapsed_ms=1.0,
            )
        return ProviderResult(lines=[], elapsed_ms=1.0)


def test_auto_language_falls_back_to_arabic_on_empty_default() -> None:
    from app.modules.ocr.service import process_document

    provider = _LanguageAwareProvider()
    result = process_document(
        _png_with_lines(0.0),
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


class _LatinProvider:
    name = "stub"
    model_id = "stub-1"

    def __init__(self) -> None:
        from app.modules.ocr.contract import Capabilities

        self.capabilities = Capabilities(
            word_box=True, char_box=False, rec_tiers=("small",), languages=("ch", "en")
        )
        self.calls: list[str | None] = []

    def health_check(self) -> bool:
        return True

    def execute(self, image_bytes: bytes, options: ProviderOptions) -> ProviderResult:
        self.calls.append(options.language_hint)
        return ProviderResult(
            lines=[
                OcrLine(
                    text="Hello invoice total 100",
                    score=0.98,
                    box=[[0.0, 0.0], [100.0, 0.0], [100.0, 20.0], [0.0, 20.0]],
                )
            ],
            elapsed_ms=1.0,
        )


def test_auto_language_keeps_default_for_latin_no_rerun() -> None:
    from app.modules.ocr.service import process_document

    provider = _LatinProvider()
    result = process_document(
        _png_with_lines(0.0),
        "png",
        max_pages=5,
        provider=provider,
        profile="none",
        language_hint="auto",
    )
    assert result.text == "Hello invoice total 100"
    assert result.language_detected == "ch"
    assert provider.calls == [None]  # single pass, default rec


def test_explicit_language_hint_preserved() -> None:
    from app.modules.ocr.service import process_document

    provider = _LatinProvider()
    result = process_document(
        _png_with_lines(0.0),
        "png",
        max_pages=5,
        provider=provider,
        profile="none",
        language_hint="ar",
    )
    assert result.language_detected == "arabic"
    assert provider.calls == ["arabic"]
