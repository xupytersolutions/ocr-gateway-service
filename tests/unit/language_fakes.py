# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

from app.modules.ocr.contract import Capabilities
from app.modules.ocr.types import OcrLine, ProviderOptions, ProviderResult


class LanguageAwareProvider:
    name = "stub"
    model_id = "stub-1"

    def __init__(self) -> None:
        self.capabilities = Capabilities(
            word_box=True, char_box=False, rec_tiers=("small",), languages=("ch", "arabic", "en")
        )
        self.calls: list[str | None] = []

    def health_check(self) -> bool:
        return True

    def execute(self, image_bytes: bytes, options: ProviderOptions) -> ProviderResult:
        self.calls.append(options.language_hint)
        if options.language_hint == "arabic":
            return ProviderResult(
                lines=[
                    OcrLine(
                        text="مرحبا بالعالم",
                        score=0.95,
                        box=[[0.0, 0.0], [100.0, 0.0], [100.0, 20.0], [0.0, 20.0]],
                    )
                ],
                elapsed_ms=1.0,
            )
        return ProviderResult(lines=[], elapsed_ms=1.0)
