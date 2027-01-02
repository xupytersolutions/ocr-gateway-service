# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import numpy as np

from app.modules.ocr.contract import CellBox, TableRegion
from app.modules.ocr.errors import TableUnavailableError


def bordered_png() -> bytes:
    import cv2

    from app.modules.ocr.preprocess import encode_png

    img = np.full((300, 400, 3), 255, dtype=np.uint8)
    for x in (50, 200, 350):
        cv2.line(img, (x, 50), (x, 250), (0, 0, 0), 2)
    for y in (50, 150, 250):
        cv2.line(img, (50, y), (350, y), (0, 0, 0), 2)
    return encode_png(img)


class GridTableProvider:
    """Stub table provider: one region, 2x1 structure splitting at x=300."""

    name = "stub-table"

    def health_check(self) -> bool:
        return True

    def detect_regions(self, image_bytes: bytes):  # type: ignore[no-untyped-def]
        return [TableRegion(bbox=(50.0, 50.0, 350.0, 250.0), confidence=0.99)]

    def structure(self, crop_bytes: bytes):  # type: ignore[no-untyped-def]
        return [
            CellBox(bbox=(0.0, 0.0, 100.0, 200.0), row=0, col=0),
            CellBox(bbox=(100.0, 0.0, 300.0, 200.0), row=0, col=1),
        ]


class FailingTableProvider(GridTableProvider):
    def structure(self, crop_bytes: bytes):  # type: ignore[no-untyped-def]
        raise TableUnavailableError("no structure model")
