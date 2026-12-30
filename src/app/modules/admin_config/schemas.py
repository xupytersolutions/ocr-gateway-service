from pydantic import BaseModel, Field


class ConfigUpsert(BaseModel):
    value: object
    description: str | None = Field(default=None, max_length=2000)
