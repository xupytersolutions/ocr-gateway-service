# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

from app.modules.ocr.contract import Capabilities, CellBox
from app.modules.ocr.types import OcrLine, ProviderOptions, ProviderResult, WordBox


def word(text: str, x0: float, y0: float, x1: float, y1: float, score: float = 0.99) -> WordBox:
    return WordBox(
        text=text,
        score=score,
        box=[[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
    )


def grid(cols: tuple[float, ...], rows_: tuple[float, ...]) -> list[CellBox]:
    cells: list[CellBox] = []
    for row in range(len(rows_) - 1):
        for col in range(len(cols) - 1):
            cells.append(
                CellBox(
                    bbox=(cols[col], rows_[row], cols[col + 1], rows_[row + 1]),
                    row=row,
                    col=col,
                )
            )
    return cells


class StubOcrProvider:
    name = "stub"
    model_id = "stub-1"

    def __init__(self) -> None:
        self.capabilities = Capabilities(
            word_box=True, char_box=True, rec_tiers=("small",), languages=("ch",)
        )
        self.char_calls = 0

    def health_check(self) -> bool:
        return True

    def execute(self, image_bytes: bytes, options: ProviderOptions) -> ProviderResult:
        if options.return_single_char_box:
            self.char_calls += 1
            chars = [word(ch, 70 + i * 6, 10, 76 + i * 6, 40) for i, ch in enumerate("25,000.0Rs")]
            return ProviderResult(
                lines=[
                    OcrLine(
                        text="25,000.0Rs",
                        score=0.99,
                        box=[[0.0, 0.0], [200.0, 0.0], [200.0, 50.0], [0.0, 50.0]],
                        chars=chars,
                    )
                ]
            )
        lines = [
            OcrLine(
                text="25,000.0Rs",
                score=0.99,
                box=[[120.0, 60.0], [180.0, 60.0], [180.0, 90.0], [120.0, 90.0]],
                words=[word("25,000.0Rs", 120, 60, 180, 90)],
            )
        ]
        return ProviderResult(lines=lines)
