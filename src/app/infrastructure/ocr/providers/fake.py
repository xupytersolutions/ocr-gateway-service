from app.modules.ocr.contract import Capabilities
from app.modules.ocr.types import OcrLine, ProviderOptions, ProviderResult


class FakeProvider:
    name = "fake"
    model_id = "fake-1"

    def __init__(
        self,
        texts: list[str] | None = None,
        score: float = 0.99,
    ) -> None:
        self._texts = texts if texts is not None else ["FAKE OCR TEXT"]
        self._score = score
        self.calls: list[ProviderOptions] = []
        self.capabilities = Capabilities(
            word_box=True,
            char_box=False,
            rec_tiers=("small", "medium"),
            languages=("ch", "multi"),
        )

    def health_check(self) -> bool:
        return True

    def execute(self, image_bytes: bytes, options: ProviderOptions) -> ProviderResult:
        self.calls.append(options)
        lines: list[OcrLine] = []
        for index, text in enumerate(self._texts):
            y = index * 50
            lines.append(
                OcrLine(
                    text=text,
                    score=self._score,
                    box=[
                        [0.0, float(y)],
                        [800.0, float(y)],
                        [800.0, float(y + 40)],
                        [0.0, float(y + 40)],
                    ],
                    words=[],
                )
            )
        return ProviderResult(lines=lines, elapsed_ms=1.0)
