import asyncio
import logging
from datetime import UTC, datetime
from math import ceil
from time import monotonic

import feedparser
import httpx

from app.news.models import Article, Source, SourceStatus
from app.news.normalize import deduplicate, normalize

logger = logging.getLogger(__name__)
FEED_BYTES = 2 * 1024 * 1024
FEED_ENTRIES = 100


def parse_feed(body: bytes, source: Source, checked_at: datetime):
    parsed = feedparser.parse(body)
    if not parsed.version or (parsed.bozo and not parsed.entries):
        raise ValueError("Invalid RSS or Atom content")
    articles = []
    for entry in parsed.entries[:FEED_ENTRIES]:
        try:
            if article := normalize(entry, source, checked_at):
                articles.append(article)
        except (ValueError, TypeError, AttributeError):
            logger.debug("Skipped a malformed entry in %s", source.id)
    return articles


class NewsCollector:
    def __init__(self, sources, *, ttl, concurrency, timeout, refresh_interval, transport=None, store=None):
        self.sources = sources
        self.ttl = ttl
        self.timeout = timeout
        self.refresh_interval = refresh_interval
        self.transport = transport
        self.store = store
        self.semaphore = asyncio.Semaphore(concurrency)
        self.lock = asyncio.Lock()
        self.expires_at = 0.0
        self.next_manual_at = 0.0
        self.articles: list[Article] = []
        self.by_source: dict[str, tuple[float, list[Article]]] = {}
        self.statuses = [SourceStatus(source=source) for source in sources]

    async def source_statuses(self):
        if self.store is not None:
            return await self.store.statuses(self.sources)
        return self.statuses

    async def _fetch(self, client, source):
        checked_at = datetime.now(UTC)
        try:
            async with self.semaphore, asyncio.timeout(self.timeout):
                async with client.stream("GET", str(source.feed_url)) as response:
                    response.raise_for_status()
                    body = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        if len(body) + len(chunk) > FEED_BYTES:
                            raise ValueError("Feed exceeds size limit")
                        body.extend(chunk)
                articles = await asyncio.to_thread(parse_feed, bytes(body), source, checked_at)
        except (httpx.HTTPError, TimeoutError, ValueError) as exc:
            if isinstance(exc, httpx.HTTPStatusError):
                error = f"HTTP {exc.response.status_code}"
            elif isinstance(exc, (TimeoutError, httpx.TimeoutException)):
                error = "Feed timed out"
            elif isinstance(exc, ValueError):
                error = str(exc)
            else:
                error = "Could not reach feed"
            logger.warning("RSS collection failed for %s: %s", source.id, error)
            return SourceStatus(source=source, state="error", checked_at=checked_at, error=error), []
        return SourceStatus(source=source, state="ok", checked_at=checked_at, article_count=len(articles)), articles

    async def collect(self, *, force=False, scheduled=False) -> int:
        async with self.lock:
            now = monotonic()
            started = datetime.now(UTC)
            if force:
                if self.next_manual_at > now:
                    return ceil(self.next_manual_at - now)
                if self.store is not None:
                    last = await self.store.last_collection(manual=True)
                    if last and (remaining := self.refresh_interval - (started - last).total_seconds()) > 0:
                        return ceil(remaining)
                self.next_manual_at = now + self.refresh_interval
            elif not scheduled and now < self.expires_at:
                return 0
            elif self.store is not None:
                last = await self.store.last_collection()
                if last:
                    elapsed = max(0, (started - last).total_seconds())
                    reuse_seconds = min(self.ttl, 30) if scheduled else self.ttl
                    if elapsed < reuse_seconds:
                        self.expires_at = now + self.ttl - elapsed
                        return 0

            async with httpx.AsyncClient(
                timeout=self.timeout, follow_redirects=False, transport=self.transport,
                headers={"User-Agent": "NewsIntelligence/0.1 (RSS reader)", "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"},
            ) as client:
                results = await asyncio.gather(*(self._fetch(client, source) for source in self.sources))

            now = monotonic()
            if self.store is not None:
                articles = await asyncio.to_thread(deduplicate, [article for _, entries in results for article in entries])
                await self.store.save_collection(results, articles, started, force)
                self.statuses = [status for status, _ in results]
                self.expires_at = now + self.ttl
                if force:
                    self.next_manual_at = now + self.refresh_interval
                return 0

            for status, articles in results:
                if status.state == "ok":
                    self.by_source[status.source.id] = (now, articles)
            self.by_source = {
                source: (collected, articles)
                for source, (collected, articles) in self.by_source.items()
                if now - collected < max(self.ttl * 4, 3600)
            }
            self.articles = await asyncio.to_thread(
                deduplicate,
                [article for source in self.sources
                 if source.id in self.by_source for article in self.by_source[source.id][1]],
            )
            self.statuses = [status for status, _ in results]
            self.expires_at = now + self.ttl
            if force:
                self.next_manual_at = now + self.refresh_interval
            return 0

