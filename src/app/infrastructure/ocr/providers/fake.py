from app.modules.ocr.contract import Capabilities
from app.modules.ocr.types import OcrLine, ProviderOptions, ProviderResult, WordBox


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
            char_box=True,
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
            chars: list[WordBox] = []
            if options.return_single_char_box and text:
                step = 800.0 / len(text)
                chars = [
                    WordBox(
                        text=ch,
                        score=self._score,
                        box=[
                            [pos * step, float(y)],
                            [(pos + 1) * step, float(y)],
                            [(pos + 1) * step, float(y + 40)],
                            [pos * step, float(y + 40)],
                        ],
                    )
                    for pos, ch in enumerate(text)
                ]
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
                    chars=chars,
                )
            )
        return ProviderResult(lines=lines, elapsed_ms=1.0)
