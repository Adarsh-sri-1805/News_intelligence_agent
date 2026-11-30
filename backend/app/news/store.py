from collections import OrderedDict
from datetime import UTC, datetime
from time import monotonic

import httpx
from pydantic import ValidationError

from app.news.models import Article, PublicAnalysis, PublicExplanation, SourceStatus
from app.news.normalize import canonical_url

ARTICLE_FIELDS = ",".join(Article.model_fields)


class SupabaseNewsStore:
    def __init__(self, url: str, key: str, *, transport=None):
        self.url = url.rstrip("/")
        self.headers = {"apikey": key}
        if not key.startswith("sb_secret_"):
            self.headers["Authorization"] = f"Bearer {key}"
        self.transport = transport
        self.pages = OrderedDict()
        self.generation = 0

    async def request(self, method, path, **kwargs):
        async with httpx.AsyncClient(
            base_url=self.url + "/rest/v1/",
            headers=self.headers,
            timeout=10,
            transport=self.transport,
        ) as client:
            response = await client.request(method, path, **kwargs)
            response.raise_for_status()
            return response

    async def last_collection(self, *, manual=False):
        filters = {"trigger": "eq.manual"} if manual else {}
        response = await self.request("GET", "collection_runs", params={
            "select": "finished_at", "order": "finished_at.desc", "limit": 1, **filters,
        })
        rows = response.json()
        return datetime.fromisoformat(rows[0]["finished_at"]) if rows else None

    async def statuses(self, sources):
        response = await self.request("GET", "news_sources", params={
            "id": f"in.({','.join(source.id for source in sources)})",
        })
        by_id = {row["id"]: row for row in response.json()}
        return [
            SourceStatus(source=source, **by_id.get(source.id, {}))
            for source in sources
        ]

    async def save_collection(self, results, articles, started, manual):
        source_rows = []
        source_ids = {}
        for status, entries in results:
            source_rows.append(status.source.model_dump(mode="json") | status.model_dump(mode="json", exclude={"source"}))
            for article in entries:
                source_ids.setdefault(article.id, status.source.id)
        payload = {
            "sources": source_rows,
            "articles": [
                article.model_dump(mode="json") | {
                    "source_id": source_ids[article.id],
                    "canonical_url": canonical_url(article.original_url),
                }
                for article in articles
            ],
            "started": started.isoformat(),
            "finished": datetime.now(UTC).isoformat(),
            "manual": manual,
        }
        await self.request("POST", "rpc/store_collection", json=payload)
        self.generation += 1
        self.pages.clear()

    async def page(self, category, query, sort, page, page_size, *, source=None, from_date=None, to_date=None, importance=None):
        key = (category, query, sort, page, page_size, source, from_date, to_date, importance)
        cached = self.pages.get(key)
        if cached and monotonic() < cached[0]:
            self.pages.move_to_end(key)
            return cached[1]

        generation = self.generation
        payload = {"topic": category, "query": query, "page_number": page, "page_size": page_size}
        if source or from_date or to_date or importance is not None or sort in {"relevance", "importance"}:
            rpc = "discover_news_articles"
            payload.update(
                ordering=sort, publisher=source, from_day=from_date.isoformat() if from_date else None,
                through_day=to_date.isoformat() if to_date else None, minimum_importance=importance,
            )
        else:
            rpc = "list_news_articles"
            payload["oldest"] = sort == "oldest"
        response = await self.request("POST", f"rpc/{rpc}", json=payload)
        data = response.json()
        result = ([Article.model_validate(row) for row in data["items"]], data["total"])
        if generation == self.generation:
            self.pages[key] = (monotonic() + 30, result)
            self.pages.move_to_end(key)
            if len(self.pages) > 128:
                self.pages.popitem(last=False)
        return result

    async def article(self, article_id):
        response = await self.request("GET", "articles", params={
            "select": ARTICLE_FIELDS, "id": f"eq.{article_id}", "limit": 1,
        })
        rows = response.json()
        return Article.model_validate(rows[0]) if rows else None

    async def _analysis_rows(self, articles):
        if not articles:
            return []
        ids = ",".join(article.id for article in articles)
        try:
            response = await self.request("GET", "current_article_analysis", params={
                "select": "article_id,status,summary,tags,updated_at,metadata", "article_id": f"in.({ids})",
            })
        except httpx.HTTPError:
            # Optional enrichment must leave public news readable.
            return []
        return response.json()

    @staticmethod
    def _public_analysis(row):
        try:
            return PublicAnalysis.model_validate(row["metadata"] | row)
        except (KeyError, TypeError, ValidationError):
            return None

    async def analyses(self, articles):
        results = {}
        for row in await self._analysis_rows(articles):
            if analysis := self._public_analysis(row):
                results[row["article_id"]] = analysis
        return results

    async def article_analysis(self, article):
        rows = await self._analysis_rows([article])
        if not rows:
            return {}
        row = rows[0]
        detail = {}
        if analysis := self._public_analysis(row):
            detail["analysis"] = analysis.model_dump()
        metadata = row.get("metadata")
        if isinstance(metadata, dict):
            explanations = {}
            for depth in ("technical", "simplified"):
                if metadata.get(depth):
                    try:
                        explanations[depth] = PublicExplanation.model_validate(metadata[depth])
                    except ValidationError:
                        continue
            if explanations:
                detail["explanations"] = explanations
        return detail

