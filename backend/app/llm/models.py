from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.llm.config import ProviderName

Task = Literal[
    "summarization", "classification", "keywords", "relevance", "takeaways",
    "reasoning", "security_analysis", "research", "comparison", "conversation",
]
Category = Literal["ai-technology", "ai-security", "other"]
EvidenceId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=120)]
Bullet = Annotated[str, StringConstraints(min_length=1, max_length=350)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class ChatTurn(StrictModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=400)


class AnalysisRequest(StrictModel):
    task: Task
    article_ids: list[EvidenceId] = Field(default_factory=list, max_length=5)
    question: str = Field(default="", max_length=1000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def validate_inputs(self):
        if len(set(self.article_ids)) != len(self.article_ids):
            raise ValueError("Article IDs must be distinct")
        if self.task in ARTICLE_TASKS:
            if len(self.article_ids) != 1 or self.question or self.history:
                raise ValueError("This task requires exactly one article and no question or history")
        elif self.task == "comparison" and len(self.article_ids) < 2:
            raise ValueError("Comparison requires at least two articles")
        elif self.task == "conversation" and not self.question:
            raise ValueError("Conversation requires a question")
        elif not self.article_ids and not self.question:
            raise ValueError("Provide article evidence or a question")
        if self.history and self.task != "conversation":
            raise ValueError("History is only supported for conversation")
        return self


class Summary(StrictModel):
    summary: str = Field(min_length=1, max_length=1000)


class Classification(StrictModel):
    category: Category
    tags: list[ShortText] = Field(max_length=8)


class Keywords(StrictModel):
    keywords: list[ShortText] = Field(max_length=10)


class Relevance(StrictModel):
    score: int = Field(ge=0, le=100)
    explanation: Bullet


class Takeaways(StrictModel):
    takeaways: list[Bullet] = Field(min_length=1, max_length=5)


class Insight(StrictModel):
    answer: str = Field(min_length=1, max_length=2400)
    citations: list[Annotated[int, Field(ge=1, le=5)]] = Field(max_length=5)
    limitations: list[Bullet] = Field(max_length=4)


ARTICLE_TASKS = {
    "summarization": Summary,
    "classification": Classification,
    "keywords": Keywords,
    "relevance": Relevance,
    "takeaways": Takeaways,
}
AnalysisOutput = Summary | Classification | Keywords | Relevance | Takeaways | Insight


class AnalysisResponse(StrictModel):
    task: Task
    provider: ProviderName
    model: str
    cached: bool = False
    result: AnalysisOutput


class ProviderFailure(BaseModel):
    task: str
    reason: str
    occurred_at: datetime


class ProviderMetrics(BaseModel):
    last_error: ProviderFailure | None = None
    pipeline_requests_today: int
    pipeline_requests_per_day: int
    provider: ProviderName
    model: str
    availability: Literal["disabled", "unverified", "available", "degraded", "cooldown"]
    requests_today: int
    failed_requests_today: int
    input_tokens_today: int
    output_tokens_today: int
    total_tokens_today: int
    quota_tokens_today: int
    average_latency_ms: float | None
    cache_hits_today: int
    cache_misses_today: int
    cache_hit_rate: float | None
    fallback_requests_today: int
    requests_per_day: int
    tokens_per_day: int
    requests_per_minute: int
    tokens_per_minute: int
    requests_last_minute: int
    quota_tokens_last_minute: int
    queued: int

