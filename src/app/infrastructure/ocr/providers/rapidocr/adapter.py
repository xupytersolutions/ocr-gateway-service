# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
import time
from typing import Any

from app.config import settings
from app.modules.ocr.contract import Capabilities
from app.modules.ocr.errors import ProviderExecutionError, ProviderUnavailableError
from app.modules.ocr.types import OcrLine, ProviderOptions, ProviderResult, WordBox

_V5_LANGS = frozenset(
    {
        "arabic",
        "japan",
        "korean",
        "latin",
        "cyrillic",
        "devanagari",
        "el",
        "ta",
        "te",
        "th",
        "eslav",
        "en",
    }
)
_KNOWN_LANGS = _V5_LANGS | {"ch", "multi"}


class RapidOcrProvider:
    name = "rapidocr"
    model_id = "PP-OCRv6-small"

    def __init__(self) -> None:
        tiers: tuple[str, ...] = ("small",)
        if settings.rapidocr_rec_medium_model_path:
            tiers = ("small", "medium")
        self.capabilities = Capabilities(
            word_box=True,
            char_box=True,
            rec_tiers=tiers,
            languages=tuple(sorted(_KNOWN_LANGS)),
        )
        self._engines: dict[tuple[str, str, bool], Any] = {}

    def health_check(self) -> bool:
        return True

    def _engine(self, options: ProviderOptions) -> Any:
        lang = options.language_hint or "ch"
        if lang not in _KNOWN_LANGS:
            raise ProviderUnavailableError(f"Unsupported language hint: {lang}")
        key = (lang, options.rec_tier, options.return_single_char_box)
        cached = self._engines.get(key)
        if cached is not None:
            return cached
        try:
            from rapidocr import RapidOCR
            from rapidocr.utils.typings import LangRec, ModelType, OCRVersion
        except Exception as exc:
            raise ProviderUnavailableError("RapidOCR is not available") from exc
        params: dict[str, Any] = {
            "Global.return_word_box": options.return_word_box,
            "Global.return_single_char_box": options.return_single_char_box,
            "EngineConfig.onnxruntime.intra_op_num_threads": settings.ort_intra_op_threads,
            "EngineConfig.onnxruntime.inter_op_num_threads": settings.ort_inter_op_threads,
        }
        if lang in _V5_LANGS:
            params.update(
                {
                    "Rec.lang_type": LangRec(lang),
                    "Rec.ocr_version": OCRVersion.PPOCRV5,
                    "Rec.model_type": ModelType.MOBILE,
                }
            )
        elif options.rec_tier == "medium" and settings.rapidocr_rec_medium_model_path:
            params["Rec.model_path"] = settings.rapidocr_rec_medium_model_path
        try:
            engine = RapidOCR(params=params)
        except Exception as exc:
            raise ProviderUnavailableError("RapidOCR engine failed to load") from exc
        self._engines[key] = engine
        return engine

    def execute(self, image_bytes: bytes, options: ProviderOptions) -> ProviderResult:
        engine = self._engine(options)
        started = time.perf_counter()
        try:
            out = engine(
                image_bytes,
                return_word_box=options.return_word_box,
                return_single_char_box=options.return_single_char_box,
            )
        except Exception as exc:
            raise ProviderExecutionError("RapidOCR execution failed") from exc
        elapsed_ms = (time.perf_counter() - started) * 1000
        txts_raw = getattr(out, "txts", None)
        scores_raw = getattr(out, "scores", None)
        boxes_raw = getattr(out, "boxes", None)
        txts = list(txts_raw) if txts_raw is not None else []
        scores = list(scores_raw) if scores_raw is not None else []
        boxes = list(boxes_raw) if boxes_raw is not None else []
        word_results = getattr(out, "word_results", None) or ()
        lines: list[OcrLine] = []
        for index, text in enumerate(txts):
            units: list[WordBox] = []
            if index < len(word_results):
                for word in word_results[index] or ():
                    w_text, w_score, w_box = word[0], word[1], word[2]
                    if w_box is None:
                        continue
                    units.append(
                        WordBox(
                            text=str(w_text),
                            score=float(w_score),
                            box=[[float(x), float(y)] for x, y in w_box],
                        )
                    )
            box = boxes[index] if index < len(boxes) else []
            lines.append(
                OcrLine(
                    text=str(text),
                    score=float(scores[index]) if index < len(scores) else 0.0,
                    box=[[float(x), float(y)] for x, y in box],
                    words=[] if options.return_single_char_box else units,
                    chars=units if options.return_single_char_box else [],
                )
            )
        return ProviderResult(lines=lines, elapsed_ms=elapsed_ms)
