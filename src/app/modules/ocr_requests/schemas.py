from typing import Literal

from pydantic import BaseModel, Field

from app.modules.ocr.types import Profile

ResponseFormat = Literal["full", "text", "markdown", "lines"]


class OcrCreateRequest(BaseModel):
    source_type: Literal["base64", "url"] = "base64"
    content_base64: str | None = None
    source_url: str | None = None
    filename: str | None = Field(default=None, max_length=512)
    idempotency_key: str | None = Field(default=None, max_length=200)
    webhook_url: str | None = Field(default=None, max_length=2048)
    mode: Literal["sync", "async"] = "sync"
    profile: Profile = "auto"
    language_hint: str | None = Field(default=None, max_length=32)
    response_format: ResponseFormat = "full"


class OcrRequestOut(BaseModel):
    id: str
    status: str
    mode: str
    application_id: str
    idempotency_key: str | None = None
    filename: str | None = None
    error: dict[str, object] | None = None
    result: dict[str, object] | None = None
