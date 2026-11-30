import asyncio
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.core.owner import local_client
from app.llm.models import AnalysisRequest, AnalysisResponse, ProviderMetrics
from app.llm.router import LLMError

router = APIRouter(prefix="/llm", tags=["llm"], dependencies=[Depends(local_client)])


@router.get("/metrics", response_model=list[ProviderMetrics])
async def metrics(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        return await request.app.state.llm.metrics()
    except (OSError, sqlite3.Error):
        raise HTTPException(503, "AI metrics storage is unavailable") from None


@router.post("/analyze", response_model=AnalysisResponse)
async def analyze(body: AnalysisRequest, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    collector = request.app.state.news
    if body.article_ids and collector.store is not None:
        articles = await asyncio.gather(*(collector.store.article(id) for id in body.article_ids))
    else:
        by_id = {article.id: article for article in collector.articles}
        articles = [by_id.get(id) for id in body.article_ids]
    if any(article is None for article in articles):
        raise HTTPException(404, "Requested article was not found")

    try:
        return await request.app.state.llm.run(body, articles)
    except LLMError as exc:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else None
        raise HTTPException(exc.code, exc.detail, headers=headers) from None
    except (OSError, sqlite3.Error):
        raise HTTPException(503, "AI quota storage is unavailable") from None

