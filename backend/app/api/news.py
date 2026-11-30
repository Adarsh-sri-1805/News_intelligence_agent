import re
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from app.core.owner import local_client
from app.news.collector import NewsCollector
from app.news.models import ArticleDetail, Category, NewsPage, SourceStatus

router = APIRouter(prefix="/news", tags=["news"])
minimum_date = datetime.min.replace(tzinfo=UTC)


def get_collector(request: Request) -> NewsCollector:
    return request.app.state.news


Collector = Annotated[NewsCollector, Depends(get_collector)]


@router.get("", response_model=NewsPage)
async def list_news(
    collector: Collector,
    category: Category | None = None,
    q: Annotated[str, Query(max_length=160)] = "",
    sort: Literal["newest", "oldest", "relevance", "importance"] = "newest",
    page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 12,
    source: Annotated[str | None, Query(pattern=r"^[a-z0-9-]+$", max_length=100)] = None,
    from_date: date | None = None,
    to_date: date | None = None,
    importance: Annotated[int | None, Query(ge=0, le=100)] = None,
):
    if from_date and to_date and from_date > to_date:
        raise HTTPException(422, "The start date must be on or before the end date")
    await collector.collect()
    if collector.store is not None:
        items, total = await collector.store.page(
            category, q.strip(), sort, page, page_size, source=source, from_date=from_date, to_date=to_date,
            importance=importance,
        )
        statuses = await collector.source_statuses()
        return NewsPage(
            items=items, total=total, page=page, page_size=page_size,
            failed_sources=sum(status.state == "error" for status in statuses),
            checked_sources=sum(status.state != "pending" for status in statuses),
            analyses=await collector.store.analyses(items),
        )
    words = q.casefold().split()
    publisher = next((entry.name for entry in collector.sources if entry.id == source), None)
    articles = [
        article for article in collector.articles
        if (category is None or article.category == category)
        and (source is None or article.source == publisher)
        and (from_date is None or (article.published_at and article.published_at.date() >= from_date))
        and (to_date is None or (article.published_at and article.published_at.date() <= to_date))
        and importance is None
        and all(word in f"{article.title} {article.description} {article.source}".casefold() for word in words)
    ]
    if sort == "oldest":
        articles.sort(key=lambda article: (article.published_at or datetime.max.replace(tzinfo=UTC), article.id))
    else:
        articles.sort(key=lambda article: (article.published_at or minimum_date, article.id), reverse=True)
        if sort == "relevance":
            terms = set(re.findall(r"\w+", q.casefold()))
            articles.sort(key=lambda article: len(terms.intersection(re.findall(r"\w+", article.title.casefold()))), reverse=True)
    offset = (page - 1) * page_size
    return NewsPage(
        items=articles[offset:offset + page_size],
        total=len(articles),
        page=page,
        page_size=page_size,
        failed_sources=sum(status.state == "error" for status in collector.statuses),
        checked_sources=len(collector.statuses),
    )


@router.get("/sources", response_model=list[SourceStatus])
async def list_sources(collector: Collector):
    return await collector.source_statuses()


@router.post("/refresh", response_model=list[SourceStatus], dependencies=[Depends(local_client)])
async def refresh_news(collector: Collector):
    if retry_after := await collector.collect(force=True):
        raise HTTPException(429, "Refresh rate limit reached", headers={"Retry-After": str(retry_after)})
    return await collector.source_statuses()


@router.get("/{article_id}", response_model=ArticleDetail, response_model_exclude_unset=True)
async def get_news_article(
    collector: Collector,
    article_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")],
):
    await collector.collect()
    if collector.store is not None:
        if article := await collector.store.article(article_id):
            return ArticleDetail(**article.model_dump(), **(await collector.store.article_analysis(article)))
        raise HTTPException(404, "Article not found")
    for article in collector.articles:
        if article.id == article_id:
            return ArticleDetail(**article.model_dump())
    raise HTTPException(404, "Article not found")

