from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.news.models import Article


class Candidate(Article):
    content_revision: datetime
    attempts: int = 0


class Citation(BaseModel):
    source: str
    url: str


class StoredExplanation(BaseModel):
    explanation: str
    citations: list[Citation]
    updated_at: datetime


class JobRun(BaseModel):
    id: str
    started_at: datetime
    finished_at: datetime | None
    status: str
    article_slots: int
    summarized: int
    analyzed: int
    deferred: int
    failed: int

