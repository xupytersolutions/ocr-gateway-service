from dataclasses import dataclass
from typing import Protocol

from app.modules.ocr.types import ProviderOptions, ProviderResult


@dataclass(frozen=True)
class Capabilities:
    word_box: bool
    char_box: bool
    rec_tiers: tuple[str, ...]
    languages: tuple[str, ...]


class OcrProvider(Protocol):
    name: str
    model_id: str
    capabilities: Capabilities

    def execute(self, image_bytes: bytes, options: ProviderOptions) -> ProviderResult:
        """Recognize one page image (encoded PNG/JPEG bytes) into canonical lines."""
        ...

    def health_check(self) -> bool:
        """Report readiness without loading models."""
        ...
