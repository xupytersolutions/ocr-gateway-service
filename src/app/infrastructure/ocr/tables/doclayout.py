# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
"""PP-DocLayoutV4 ONNX region detection (D4).

Port of the PaddleX postprocess for the raw PaddleDetection outputs:
squash-resize to 800x800 (bicubic), ``im_shape`` = *resized* shape,
``scale_factor`` = [h_scale, w_scale]; outputs are
``[bbox_pred, bbox_num, qi, rel_logits, roor_logits, warp_params]`` where
each bbox row is ``[label, score, x1, y1, x2, y2, x3, y3, x4, y4]`` in
original-image coordinates. Probe-verified on the invoice fixture
(table 0.988 at the spike crop box).
"""

import time
from pathlib import Path
from typing import Any

from app.config import settings
from app.modules.ocr.contract import BBox, TableRegion
from app.modules.ocr.errors import TableUnavailableError

_LABELS: tuple[str, ...] = (
    "abstract",
    "algorithm",
    "aside_text",
    "chart",
    "content",
    "display_formula",
    "doc_title",
    "figure_title",
    "footer",
    "footer_image",
    "footnote",
    "formula_number",
    "header",
    "header_image",
    "image",
    "inline_formula",
    "number",
    "paragraph_title",
    "reference",
    "reference_content",
    "seal",
    "table",
    "text",
    "vertical_text",
    "vision_footnote",
)
_TABLE_LABEL = "table"
_SCORE_THRESHOLD = 0.5
_INPUT_SIZE = 800


def decode_detections(
    rows: Any, width: int, height: int, threshold: float = _SCORE_THRESHOLD
) -> list[TableRegion]:
    """Decode raw bbox_pred rows into table regions (pure, unit-testable)."""
    import numpy as np

    table_id = _LABELS.index(_TABLE_LABEL)
    arr = np.asarray(rows, dtype=float)
    if arr.ndim != 2 or arr.shape[0] == 0 or arr.shape[1] < 6:
        return []
    regions: list[TableRegion] = []
    for row in arr:
        label, score = int(row[0]), float(row[1])
        if label != table_id or score <= threshold:
            continue
        if arr.shape[1] >= 10:
            xs = row[2:10:2]
            ys = row[3:10:2]
            x0, x1 = float(xs.min()), float(xs.max())
            y0, y1 = float(ys.min()), float(ys.max())
        else:
            x0, y0, x1, y1 = (float(v) for v in row[2:6])
        bbox: BBox = (
            max(min(x0, x1), 0.0),
            max(min(y0, y1), 0.0),
            min(max(x0, x1), float(width)),
            min(max(y0, y1), float(height)),
        )
        if bbox[2] - bbox[0] < 20 or bbox[3] - bbox[1] < 20:
            continue
        regions.append(TableRegion(bbox=bbox, confidence=score, label=_TABLE_LABEL))
    regions.sort(key=lambda r: -r.confidence)
    kept: list[TableRegion] = []
    for region in regions:
        # Drop near-duplicates; for containment pairs keep the larger box
        # (DocLayout can emit a sub-region inside the true table box, and
        # the sub-region may score higher).
        replaced = False
        dropped = False
        for index, other in enumerate(kept):
            if _iou(region.bbox, other.bbox) > 0.6:
                dropped = True
                break
            if _containment(region.bbox, other.bbox) > 0.8:
                area = (region.bbox[2] - region.bbox[0]) * (region.bbox[3] - region.bbox[1])
                other_area = (other.bbox[2] - other.bbox[0]) * (other.bbox[3] - other.bbox[1])
                if area > other_area * 1.2:
                    kept[index] = region
                    replaced = True
                else:
                    dropped = True
                break
        if not dropped and not replaced:
            kept.append(region)
    kept.sort(key=lambda r: (r.bbox[1], r.bbox[0]))
    return kept


def _containment(a: BBox, b: BBox) -> float:
    width = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    height = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = width * height
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return inter / smaller if smaller > 0 else 0.0


def _iou(a: BBox, b: BBox) -> float:
    width = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    height = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = width * height
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


class DocLayoutRegionDetector:
    name = "doclayout"

    def __init__(self, model_path: str | None = None) -> None:
        self._path = model_path if model_path is not None else settings.doclayout_model_path
        self._session: Any = None

    def health_check(self) -> bool:
        return bool(self._path and Path(self._path).is_file())

    def _model(self) -> Any:
        if self._session is not None:
            return self._session
        if not self._path or not Path(self._path).is_file():
            raise TableUnavailableError("PP-DocLayoutV4 model path is not configured")
        try:
            import onnxruntime as ort

            options = ort.SessionOptions()
            options.intra_op_num_threads = settings.ort_intra_op_threads
            options.inter_op_num_threads = settings.ort_inter_op_threads
            self._session = ort.InferenceSession(
                self._path, sess_options=options, providers=["CPUExecutionProvider"]
            )
        except Exception as exc:
            raise TableUnavailableError("PP-DocLayoutV4 model failed to load") from exc
        return self._session

    def detect_regions(self, image_bytes: bytes) -> list[TableRegion]:
        from app.modules.ocr.preprocess import decode_image, image_size

        session = self._model()
        arr = decode_image(image_bytes)
        width, height = image_size(arr)
        import cv2
        import numpy as np

        resized = cv2.resize(arr, (_INPUT_SIZE, _INPUT_SIZE), interpolation=cv2.INTER_CUBIC)
        tensor = resized[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        inputs = {
            "image": tensor,
            "im_shape": np.array([[_INPUT_SIZE, _INPUT_SIZE]], dtype=np.float32),
            "scale_factor": np.array(
                [[_INPUT_SIZE / height, _INPUT_SIZE / width]], dtype=np.float32
            ),
        }
        started = time.perf_counter()
        try:
            outputs = session.run(None, inputs)
        except Exception as exc:
            raise TableUnavailableError("PP-DocLayoutV4 inference failed") from exc
        _ = started
        if not outputs:
            return []
        return decode_detections(outputs[0], width, height)
