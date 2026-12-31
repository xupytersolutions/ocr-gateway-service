from app.config import settings
from app.modules.ocr.contract import OcrProvider, TableProvider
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


_table_provider_cache: dict[tuple[str | None, str | None], TableProvider] = {}


def get_table_provider() -> TableProvider:
    """Process-wide table provider (model sessions are built once)."""
    key = (settings.doclayout_model_path, settings.slanet_model_path)
    cached = _table_provider_cache.get(key)
    if cached is not None:
        return cached
    from app.infrastructure.ocr.tables.default import DefaultTableProvider

    provider: TableProvider = DefaultTableProvider()
    _table_provider_cache[key] = provider
    return provider


def reset_table_provider_cache() -> None:
    _table_provider_cache.clear()
