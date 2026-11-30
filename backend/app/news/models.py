from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl

Category = Literal["ai-technology", "ai-security"]


class Source(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    name: str
    feed_url: HttpUrl
    website_url: HttpUrl
    category: Category


class Article(BaseModel):
    id: str
    title: str
    description: str
    source: str
    original_url: str
    image_url: str | None
    published_at: datetime | None
    category: Category
    collected_at: datetime


class SourceStatus(BaseModel):
    source: Source
    state: Literal["pending", "ok", "error"] = "pending"
    checked_at: datetime | None = None
    article_count: int = 0
    error: str | None = None


class AnalysisCitation(BaseModel):
    source: str
    url: HttpUrl


class PublicAnalysis(BaseModel):
    status: Literal["pending", "processing", "retrying", "summarized", "analyzed", "failed"]
    updated_at: datetime
    summary: str | None = None
    tags: list[str] = Field(default_factory=list)
    takeaways: list[str] = Field(default_factory=list)
    importance: int | None = Field(default=None, ge=0, le=100)
    relevance: int | None = Field(default=None, ge=0, le=100)
    classification: str | None = None
    why_it_matters: str | None = None
    risks: list[str] = Field(default_factory=list)
    mitigations: list[str] = Field(default_factory=list)
    citations: list[AnalysisCitation] = Field(default_factory=list)


class NewsPage(BaseModel):
    items: list[Article]
    total: int
    page: int
    page_size: int
    failed_sources: int
    checked_sources: int
    analyses: dict[str, PublicAnalysis] = Field(default_factory=dict)


class PublicExplanation(BaseModel):
    explanation: str
    citations: list[AnalysisCitation]
    updated_at: datetime


class ArticleDetail(Article):
    analysis: PublicAnalysis | None = None
    explanations: dict[Literal["technical", "simplified"], PublicExplanation] = Field(default_factory=dict)

