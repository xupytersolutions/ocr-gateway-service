# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from app.modules.ocr.errors import InvalidDocumentError, TooManyPagesError, UnsupportedFormatError

FORMATS = ("pdf", "png", "jpeg", "bmp", "tiff")


def detect_format(data: bytes) -> str:
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"BM"):
        return "bmp"
    if data.startswith((b"II*\x00", b"MM\x00*")):
        return "tiff"
    raise UnsupportedFormatError(
        "Document format is not supported (expected PDF/PNG/JPEG/BMP/TIFF)"
    )


def extension_for(fmt: str) -> str:
    return {"pdf": ".pdf", "jpeg": ".jpg"}.get(fmt, f".{fmt}")


def pdf_page_count(data: bytes) -> int:
    try:
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as doc:
            return len(doc)
    except Exception as exc:
        raise InvalidDocumentError("PDF document could not be read") from exc


def assert_pdf_page_limit(data: bytes, max_pages: int) -> int:
    count = pdf_page_count(data)
    if count > max_pages:
        raise TooManyPagesError(f"PDF has {count} pages, limit is {max_pages}")
    if count == 0:
        raise InvalidDocumentError("PDF document has no pages")
    return count


def rasterize_pdf(data: bytes, *, dpi: int, max_pages: int) -> list[bytes]:
    pages: list[bytes] = []
    try:
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if len(doc) > max_pages:
                raise TooManyPagesError(f"PDF has {len(doc)} pages, limit is {max_pages}")
            if len(doc) == 0:
                raise InvalidDocumentError("PDF document has no pages")
            zoom = dpi / 72.0
            matrix = pymupdf.Matrix(zoom, zoom)
            for page in doc:
                pix = page.get_pixmap(matrix=matrix, alpha=False)
                pages.append(pix.tobytes("png"))
    except (TooManyPagesError, InvalidDocumentError):
        raise
    except Exception as exc:
        raise InvalidDocumentError("PDF document could not be rasterized") from exc
    return pages
