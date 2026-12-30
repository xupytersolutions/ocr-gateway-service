from app.config import settings
from app.modules.ocr.contract import OcrProvider
from app.modules.ocr.errors import UnknownProviderError


def get_provider(name: str | None = None) -> OcrProvider:
    key = (name or settings.ocr_provider).strip().lower()
    if key == "rapidocr":
        from app.infrastructure.ocr.providers.rapidocr.adapter import RapidOcrProvider

        return RapidOcrProvider()
    if key == "fake":
        from app.infrastructure.ocr.providers.fake import FakeProvider

        return FakeProvider()
    raise UnknownProviderError(f"Unknown OCR provider: {key}")


def known_providers() -> tuple[str, ...]:
    return ("rapidocr", "fake")
