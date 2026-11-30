import asyncio
from xml.sax.saxutils import escape

import httpx
from app.core.config import Settings
from app.main import create_app
from app.news.collector import NewsCollector
from app.news.models import Source


def source(id, category="ai-technology"):
    return Source(
        id=id, name=id, feed_url=f"https://{id}.example/feed",
        website_url=f"https://{id}.example/", category=category,
    )


def item(title, url, description="", date=""):
    return f"""
        <item><title>{escape(title)}</title><link>{escape(url)}</link>
        <description><![CDATA[{description}]]></description>
        <pubDate>{date}</pubDate></item>
    """


def rss(*entries):
    return "<rss version='2.0'><channel><title>Mock RSS</title>" + "".join(entries) + "</channel></rss>"


def client_for(handler, sources):
    app = create_app(Settings(_env_file=None, news_sources=sources))
    app.state.news.transport = httpx.MockTransport(handler)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1")


def test_news_filters_paginates_sorts_and_serves_normalized_detail():
    feeds = {
        "publisher.example": rss(
            item("New language model from OpenAI", "https://publisher.example/launch?utm_source=rss",
                 '<p>Model benchmark</p><script>alert(1)</script><img src="https://publisher.example/picture.jpg">',
                 "Thu, 11 Jun 2026 10:00:00 GMT"),
            item("New language model from OpenAI!", "https://publisher.example/repost", "Benchmark"),
            item("New language models from OpenAI", "https://publisher.example/syndicated", "Benchmark"),
            item("OpenAI announces a different release", "http://www.publisher.example/launch/#share"),
            item("Old machine learning model", "https://publisher.example/old", "",
                 "Wed, 10 Jun 2026 10:00:00 GMT"),
            item("Undated AI research", "https://publisher.example/research"),
            item("Sports results", "https://publisher.example/sports"),
            item("OpenAI invalid scheme", "javascript:alert(1)"),
        ),
        "security.example": rss(
            item("AI prompt injection security research", "https://security.example/research"),
            item("Traditional browser security", "https://security.example/browser"),
        ),
    }
    requested = []

    def handler(request):
        requested.append(request.url.host)
        return httpx.Response(200, text=feeds[request.url.host])

    async def run():
        async with client_for(handler, [source("publisher"), source("security", "ai-security")]) as client:
            pending = (await client.get("/api/news/sources")).json()
            assert {entry["state"] for entry in pending} == {"pending"}
            response = await client.get("/api/news", params={"page_size": 1})
            assert response.status_code == 200
            listing = response.json()
            assert listing["total"] == 4
            article = listing["items"][0]
            assert article["title"] == "New language model from OpenAI"
            assert article["description"] == "Model benchmark"
            assert article["image_url"] == "https://publisher.example/picture.jpg"
            assert article["published_at"] == "2026-06-11T10:00:00Z"
            assert article["collected_at"]
            assert article["original_url"].endswith("?utm_source=rss")
            assert (await client.get(f"/api/news/{article['id']}")).json() == article
            assert (await client.get(f"/api/news/{'a' * 32}")).status_code == 404
            oldest = (await client.get("/api/news", params={"sort": "oldest", "page_size": 1})).json()
            assert oldest["items"][0]["title"] == "Old machine learning model"
            second = (await client.get("/api/news", params={"page": 2, "page_size": 1})).json()
            assert second["items"][0] == oldest["items"][0]
            category = (await client.get("/api/news", params={"category": "ai-security", "q": "PROMPT security"})).json()
            assert category["total"] == 1
            assert category["items"][0]["published_at"] is None
            assert (await client.get("/api/news", params={"page_size": 51})).status_code == 422
            filtered = await client.get("/api/news", params={
                "source": "publisher", "from_date": "2026-06-11", "to_date": "2026-06-11", "sort": "relevance",
            })
            assert filtered.json()["items"] == [article]
            assert (await client.get("/api/news", params={"importance": 80})).json()["total"] == 0
            assert (await client.get("/api/news", params={"from_date": "2026-06-12", "to_date": "2026-06-11"})).status_code == 422
            assert (await client.post("/api/news/refresh")).status_code == 403
            assert sorted(requested) == ["publisher.example", "security.example"]

    asyncio.run(run())


def test_partial_failures_keep_last_known_articles_and_refresh_is_protected():
    calls = 0

    def handler(request):
        nonlocal calls
        if request.url.host == "malformed.example":
            return httpx.Response(200, text="<html>not a feed</html>")
        if request.url.host == "slow.example":
            raise httpx.ReadTimeout("timeout", request=request)
        calls += 1
        if calls > 1:
            return httpx.Response(503)
        return httpx.Response(200, text=rss(item("New AI model", "https://publisher.example/model")))

    async def run():
        sources = [source("publisher"), source("malformed"), source("slow")]

        async with client_for(handler, sources) as client:
            first = (await client.get("/api/news")).json()
            assert first["failed_sources"] == 2
            assert first["total"] == 1
            assert (await client.post("/api/news/refresh")).status_code == 403
            denied = await client.post("/api/news/refresh", headers={"Origin": "https://example.org", "X-Local-Client": "1"})
            assert denied.status_code == 403
            assert calls == 1
            headers = {"X-Local-Client": "1"}
            refreshed = await client.post("/api/news/refresh", headers=headers)
            assert refreshed.status_code == 200
            assert [result["error"] for result in refreshed.json()] == [
                "HTTP 503", "Invalid RSS or Atom content", "Feed timed out",
            ]
            limited = await client.post("/api/news/refresh", headers=headers)
            assert limited.status_code == 429
            assert int(limited.headers["retry-after"]) > 0
            stale = (await client.get("/api/news")).json()
            assert stale["failed_sources"] == 3
            assert stale["items"] == first["items"]
            assert calls == 2

    asyncio.run(run())


def test_concurrency_cap_and_simultaneous_reads_share_collection():
    running = peak = requests = 0

    async def handler(request):
        nonlocal running, peak, requests
        running += 1
        requests += 1
        peak = max(peak, running)
        await asyncio.sleep(0.01)
        running -= 1
        return httpx.Response(200, text=rss())

    async def run():
        collector = NewsCollector(
            [source(f"feed-{index}") for index in range(5)],
            ttl=900, concurrency=2, timeout=1, refresh_interval=60,
            transport=httpx.MockTransport(handler),
        )
        await asyncio.gather(collector.collect(), collector.collect())
        assert peak == 2
        assert requests == 5
        assert {status.state for status in collector.statuses} == {"ok"}

    asyncio.run(run())

