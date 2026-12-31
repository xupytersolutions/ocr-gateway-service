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


BBox = tuple[float, float, float, float]


@dataclass(frozen=True)
class TableRegion:
    """A detected table region in page coordinates (x0, y0, x1, y1)."""

    bbox: BBox
    confidence: float = 1.0
    label: str = "table"


@dataclass(frozen=True)
class CellBox:
    """One structure cell in crop coordinates, with logical grid position."""

    bbox: BBox
    row: int
    col: int
    row_span: int = 1
    col_span: int = 1


class TableProvider(Protocol):
    name: str

    def detect_regions(self, image_bytes: bytes) -> list[TableRegion]:
        """Locate table regions on a page image. Empty when unavailable/none."""
        ...

    def structure(self, crop_bytes: bytes) -> list[CellBox]:
        """Return structure-only cells for one table crop (crop coordinates)."""
        ...

    def health_check(self) -> bool:
        """Report readiness without loading models."""
        ...
