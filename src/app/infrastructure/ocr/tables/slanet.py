# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
"""SLANet-plus structure-only adapter via RapidTable (D4).

``use_ocr=False``: RapidTable returns cell boxes + logic points only; cell
text comes from our own RapidOCR word/char assignment in the service.
"""

from typing import Any

from app.config import settings
from app.modules.ocr.contract import CellBox
from app.modules.ocr.errors import TableUnavailableError


class SlanetStructureProvider:
    name = "slanet-plus"

    def __init__(self, model_path: str | None = None) -> None:
        self._path = model_path if model_path is not None else settings.slanet_model_path
        self._engine: Any = None

    def health_check(self) -> bool:
        return self._engine is not None

    def _model(self) -> Any:
        if self._engine is not None:
            return self._engine
        try:
            from rapid_table import RapidTable, RapidTableInput
            from rapid_table.main import ModelType
        except Exception as exc:
            raise TableUnavailableError("RapidTable is not available") from exc
        cfg: dict[str, Any] = {"model_type": ModelType.SLANETPLUS, "use_ocr": False}
        if self._path:
            cfg["model_dir_or_path"] = self._path
        try:
            self._engine = RapidTable(RapidTableInput(**cfg))
        except Exception as exc:
            raise TableUnavailableError("SLANet-plus model failed to load") from exc
        return self._engine

    def structure(self, crop_bytes: bytes) -> list[CellBox]:
        engine = self._model()
        try:
            result = engine(crop_bytes)
        except Exception as exc:
            raise TableUnavailableError("SLANet-plus inference failed") from exc
        boxes = result.cell_bboxes[0] if result.cell_bboxes else []
        logics = result.logic_points[0] if result.logic_points else []
        cells: list[CellBox] = []
        for quad, logic in zip(boxes, logics, strict=False):
            xs = [float(quad[i]) for i in range(0, len(quad), 2)]
            ys = [float(quad[i]) for i in range(1, len(quad), 2)]
            row, row_end, col, col_end = (int(v) for v in logic[:4])
            cells.append(
                CellBox(
                    bbox=(min(xs), min(ys), max(xs), max(ys)),
                    row=row,
                    col=col,
                    row_span=max(row_end - row + 1, 1),
                    col_span=max(col_end - col + 1, 1),
                )
            )
        if not cells:
            raise TableUnavailableError("SLANet-plus returned no cells")
        return cells
