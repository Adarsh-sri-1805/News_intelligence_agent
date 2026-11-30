import asyncio
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.owner import OwnerStore, get_owner, local_client
from app.intelligence import tracking

router = APIRouter(prefix="/intelligence", tags=["intelligence"])


@router.get("/vulnerabilities")
async def vulnerabilities(request: Request, q: Annotated[str, Query(max_length=80)] = "AI model"):
    try:
        return await request.app.state.intelligence.vulnerabilities(q.strip() or "AI model")
    except (sqlite3.Error, OSError):
        raise HTTPException(503, "Source budgets unavailable") from None


@router.get("/papers")
async def papers(request: Request, q: Annotated[str, Query(max_length=100)] = ""):
    try:
        return await request.app.state.intelligence.papers(q)
    except (sqlite3.Error, OSError):
        raise HTTPException(503, "Source budgets unavailable") from None


@router.get("/tracking")
async def track(request: Request):
    collector = request.app.state.news
    await collector.collect()
    if collector.store is not None:
        results = await asyncio.gather(
            collector.store.page("ai-security", "", "newest", 1, 50),
            collector.store.page("ai-technology", "", "newest", 1, 50),
        )
        articles = results[0][0] + results[1][0]
    else:
        articles = sorted(collector.articles, key=lambda article: article.published_at or article.collected_at, reverse=True)[:100]
    return tracking(articles)


@router.get("/personalized", dependencies=[Depends(local_client)])
async def personalized(owner: Annotated[OwnerStore, Depends(get_owner)]):
    return await owner.operation("personalized")


@router.post("/briefing", dependencies=[Depends(local_client)])
async def briefing(owner: Annotated[OwnerStore, Depends(get_owner)]):
    return await owner.operation("briefing")

