# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
import statistics
from typing import Any

from app.modules.ocr.errors import InvalidDocumentError
from app.modules.ocr.types import OcrLine


def decode_image(data: bytes) -> Any:
    import cv2
    import numpy as np

    arr = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if arr is None:
        raise InvalidDocumentError("Image document could not be decoded")
    return arr


def encode_png(arr: Any) -> bytes:
    import cv2

    ok, encoded = cv2.imencode(".png", arr)
    if not ok:
        raise InvalidDocumentError("Image could not be encoded")
    return encoded.tobytes()


def image_size(arr: Any) -> tuple[int, int]:
    height, width = arr.shape[:2]
    return int(width), int(height)


def estimate_skew_degrees(arr: Any) -> float:
    import cv2
    import numpy as np

    gray = cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, 200, minLineLength=150, maxLineGap=20)
    if lines is None:
        return 0.0
    angles: list[float] = []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        angle = float(np.degrees(np.arctan2(int(y2) - int(y1), int(x2) - int(x1))))
        if abs(angle) < 10:
            angles.append(angle)
        elif abs(angle - 180) < 10:
            angles.append(angle - 180)
        elif abs(angle + 180) < 10:
            angles.append(angle + 180)
    if not angles:
        return 0.0
    return float(statistics.median(angles))


def deskew(arr: Any, angle_degrees: float) -> Any:
    import cv2

    height, width = arr.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle_degrees, 1.0)
    return cv2.warpAffine(
        arr, matrix, (width, height), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )


def denoise_clahe(arr: Any) -> Any:
    import cv2

    denoised = cv2.bilateralFilter(arr, 9, 75, 75)
    gray = cv2.cvtColor(denoised, cv2.COLOR_BGR2GRAY)
    enhanced = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    return cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)


def upscale(arr: Any) -> Any:
    import cv2

    return cv2.resize(arr, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)


def median_line_height(lines: list[OcrLine]) -> float:
    heights: list[float] = []
    for line in lines:
        if len(line.box) >= 4:
            ys = [point[1] for point in line.box]
            heights.append(max(ys) - min(ys))
    return float(statistics.median(heights)) if heights else 0.0
