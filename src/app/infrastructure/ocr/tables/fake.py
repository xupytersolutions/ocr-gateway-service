"""Fake table provider for tests: no regions, fixed equal structure grid."""

from app.modules.ocr.contract import BBox, CellBox, TableRegion
from app.modules.ocr.preprocess import decode_image, image_size


class FakeTableProvider:
    name = "fake"

    def __init__(self, rows: int = 4, cols: int = 4, regions: list[BBox] | None = None) -> None:
        self._rows = rows
        self._cols = cols
        self._regions = regions or []

    def health_check(self) -> bool:
        return True

    def detect_regions(self, image_bytes: bytes) -> list[TableRegion]:
        return [TableRegion(bbox=bbox) for bbox in self._regions]

    def structure(self, crop_bytes: bytes) -> list[CellBox]:
        width, height = image_size(decode_image(crop_bytes))
        cells: list[CellBox] = []
        for row in range(self._rows):
            for col in range(self._cols):
                cells.append(
                    CellBox(
                        bbox=(
                            width * col / self._cols,
                            height * row / self._rows,
                            width * (col + 1) / self._cols,
                            height * (row + 1) / self._rows,
                        ),
                        row=row,
                        col=col,
                    )
                )
        return cells
