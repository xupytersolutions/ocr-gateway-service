"""Configured table provider: DocLayout regions (when a model path is set)
plus SLANet-plus structure. Region/structure failures degrade to empty /
``TableUnavailableError`` so the service can fall back to ruling lines."""

from app.config import settings
from app.modules.ocr.contract import CellBox, TableRegion
from app.modules.ocr.errors import TableUnavailableError

from .doclayout import DocLayoutRegionDetector
from .slanet import SlanetStructureProvider


class DefaultTableProvider:
    name = "doclayout+slanet-plus"

    def __init__(
        self,
        region_detector: DocLayoutRegionDetector | None = None,
        structure_provider: SlanetStructureProvider | None = None,
    ) -> None:
        self._regions = region_detector or DocLayoutRegionDetector()
        self._structure = structure_provider or SlanetStructureProvider()

    def health_check(self) -> bool:
        return True

    def detect_regions(self, image_bytes: bytes) -> list[TableRegion]:
        if not settings.doclayout_model_path:
            return []
        try:
            return self._regions.detect_regions(image_bytes)
        except TableUnavailableError:
            return []

    def structure(self, crop_bytes: bytes) -> list[CellBox]:
        return self._structure.structure(crop_bytes)
