# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import pytest

from app.modules.ocr.errors import TooManyPagesError, UnsupportedFormatError
from app.modules.ocr.ingest import assert_pdf_page_limit, detect_format, rasterize_pdf


def _make_pdf(pages: int) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    for _ in range(pages):
        page = doc.new_page(width=200, height=200)
        page.insert_text((20, 20), "Hello")
    data = doc.tobytes()
    doc.close()
    return data


def test_detect_format_magic_bytes() -> None:
    assert detect_format(b"%PDF-1.7 rest") == "pdf"
    assert detect_format(b"\x89PNG\r\n\x1a\nrest") == "png"
    assert detect_format(b"\xff\xd8\xff\xe0rest") == "jpeg"
    assert detect_format(b"BMrest") == "bmp"
    assert detect_format(b"II*\x00rest") == "tiff"


def test_detect_format_unsupported() -> None:
    with pytest.raises(UnsupportedFormatError):
        detect_format(b"hello world")


def test_pdf_page_limit_and_rasterize() -> None:
    data = _make_pdf(2)
    assert assert_pdf_page_limit(data, 5) == 2
    with pytest.raises(TooManyPagesError):
        assert_pdf_page_limit(data, 1)
    pages = rasterize_pdf(data, dpi=72, max_pages=5)
    assert len(pages) == 2
    assert pages[0].startswith(b"\x89PNG")


def test_rasterize_enforces_limit() -> None:
    with pytest.raises(TooManyPagesError):
        rasterize_pdf(_make_pdf(3), dpi=72, max_pages=2)
