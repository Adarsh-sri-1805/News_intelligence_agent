from typing import Literal

from pydantic import BaseModel, Field

ProviderName = Literal["groq", "gemini"]


class Quota(BaseModel):
    requests_per_minute: int = Field(5, ge=1, le=30)
    requests_per_day: int = Field(60, ge=1, le=1000)
    tokens_per_minute: int = Field(7500, ge=1, le=250_000)
    tokens_per_day: int = Field(80_000, ge=1, le=2_000_000)
    fallback_percent: int = Field(40, ge=0, le=50)
    concurrency: int = Field(1, ge=1, le=8)
    queue_size: int = Field(4, ge=0, le=32)

