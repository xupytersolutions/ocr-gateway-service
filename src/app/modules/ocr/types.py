from typing import Literal

from pydantic import BaseModel

Point = list[float]
Box = list[Point]

RecTier = Literal["small", "medium"]
Profile = Literal["auto", "none"]


class WordBox(BaseModel):
    text: str
    score: float
    box: Box


class OcrLine(BaseModel):
    text: str
    score: float
    box: Box
    words: list[WordBox] = []
    chars: list[WordBox] = []


class ProviderResult(BaseModel):
    lines: list[OcrLine] = []
    elapsed_ms: float = 0.0

    @property
    def avg_score(self) -> float:
        if not self.lines:
            return 0.0
        return sum(line.score for line in self.lines) / len(self.lines)

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


class ProviderOptions(BaseModel):
    rec_tier: RecTier = "small"
    language_hint: str | None = None
    return_word_box: bool = True
    return_single_char_box: bool = False


class LayoutBlock(BaseModel):
    id: str
    page: int
    type: Literal["text", "table"] = "text"
    text: str
    bbox: Box
    confidence: float
    line_indices: list[int] = []
    table_ref: str | None = None


class TableCell(BaseModel):
    row: int
    col: int
    row_span: int = 1
    col_span: int = 1
    text: str = ""
    bbox: Box
    confidence: float = 0.0


class Table(BaseModel):
    id: str
    page: int
    bbox: Box
    rows: list[list[str]] = []
    cells: list[TableCell] = []
    source: Literal["slanet", "ruling"] = "slanet"
    confidence: float = 0.0


class PageResult(BaseModel):
    page: int
    width: int
    height: int
    text: str
    lines: list[OcrLine] = []
    avg_score: float = 0.0


class Attempt(BaseModel):
    page: int
    rung: str
    avg_score: float
    duration_ms: float
    status: Literal["selected", "rejected", "skipped"] = "rejected"


class OcrMetadata(BaseModel):
    provider: str
    model: str
    timings_ms: dict[str, float] = {}
    attempts: list[Attempt] = []


class OcrResult(BaseModel):
    text: str
    pages: list[PageResult] = []
    layout: list[LayoutBlock] = []
    tables: list[Table] = []
    language_detected: str | None = None
    warnings: list[str] = []
    metadata: OcrMetadata
