from typing import Literal

from pydantic import BaseModel, Field


class OcrCreateRequest(BaseModel):
    source_type: Literal["base64", "url"] = "base64"
    content_base64: str | None = None
    source_url: str | None = None
    filename: str | None = Field(default=None, max_length=512)
    idempotency_key: str | None = Field(default=None, max_length=200)
    webhook_url: str | None = None
    mode: Literal["sync", "async"] = "sync"


class OcrRequestOut(BaseModel):
    id: str
    status: str
    mode: str
    application_id: str
