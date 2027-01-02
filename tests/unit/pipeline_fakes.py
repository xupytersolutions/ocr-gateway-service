# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

from app.modules.ocr.contract import Capabilities
from app.modules.ocr.types import OcrLine, ProviderOptions, ProviderResult


def png_with_lines(angle: float) -> bytes:
    import cv2
    import numpy as np

    from app.modules.ocr.preprocess import encode_png

    img = np.full((400, 800, 3), 255, dtype=np.uint8)
    for y in (80, 160, 240, 320):
        cv2.line(img, (40, y), (760, y), (0, 0, 0), 3)
    if angle != 0.0:
        matrix = cv2.getRotationMatrix2D((400, 200), angle, 1.0)
        img = cv2.warpAffine(img, matrix, (800, 400), borderValue=(255, 255, 255))
    return encode_png(img)


class EscalatingProvider:
    name = "stub"
    model_id = "stub-1"

    def __init__(self) -> None:
        self.capabilities = Capabilities(
            word_box=True, char_box=False, rec_tiers=("small",), languages=("ch",)
        )
        self.calls = 0

    def health_check(self) -> bool:
        return True

    def execute(self, image_bytes: bytes, options: ProviderOptions) -> ProviderResult:
        self.calls += 1
        score = 0.99 if self.calls > 1 else 0.5
        text = "ESCALATED" if self.calls > 1 else "RAW"
        return ProviderResult(
            lines=[
                OcrLine(
                    text=text,
                    score=score,
                    box=[[0.0, 0.0], [800.0, 0.0], [800.0, 40.0], [0.0, 40.0]],
                )
            ],
            elapsed_ms=1.0,
        )


class LatinProvider:
    name = "stub"
    model_id = "stub-1"

    def __init__(self) -> None:
        self.capabilities = Capabilities(
            word_box=True, char_box=False, rec_tiers=("small",), languages=("ch", "en")
        )
        self.calls: list[str | None] = []

    def health_check(self) -> bool:
        return True

    def execute(self, image_bytes: bytes, options: ProviderOptions) -> ProviderResult:
        self.calls.append(options.language_hint)
        return ProviderResult(
            lines=[
                OcrLine(
                    text="Hello invoice total 100",
                    score=0.98,
                    box=[[0.0, 0.0], [100.0, 0.0], [100.0, 20.0], [0.0, 20.0]],
                )
            ],
            elapsed_ms=1.0,
        )
