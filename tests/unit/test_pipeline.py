# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import pytest

from app.modules.ocr.errors import InvalidDocumentError, UnknownProviderError
from app.modules.ocr.factory import get_provider
from app.modules.ocr.preprocess import (
    decode_image,
    deskew,
    estimate_skew_degrees,
)
from app.modules.ocr.types import ProviderOptions
from tests.unit.pipeline_fakes import EscalatingProvider, png_with_lines


def test_estimate_skew_detects_rotation() -> None:
    arr = decode_image(png_with_lines(3.0))
    angle = estimate_skew_degrees(arr)
    assert abs(angle) > 1.0
    corrected = estimate_skew_degrees(deskew(arr, angle))
    assert abs(corrected) < abs(angle)


def test_estimate_skew_zero_for_level_image() -> None:
    arr = decode_image(png_with_lines(0.0))
    assert abs(estimate_skew_degrees(arr)) < 1.0


def test_decode_rejects_garbage() -> None:
    with pytest.raises(InvalidDocumentError):
        decode_image(b"not an image")


def test_pipeline_ladder_escalates_on_low_confidence() -> None:
    from app.modules.ocr.service import process_document

    provider = EscalatingProvider()
    result = process_document(
        png_with_lines(0.0), "png", max_pages=5, provider=provider, profile="auto"
    )
    assert provider.calls >= 2
    assert "ESCALATED" in result.text
    assert any(a.status == "selected" and a.rung != "raw" for a in result.metadata.attempts)
    assert result.layout


def test_pipeline_profile_none_skips_ladder() -> None:
    from app.modules.ocr.service import process_document

    provider = EscalatingProvider()
    result = process_document(
        png_with_lines(0.0), "png", max_pages=5, provider=provider, profile="none"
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
