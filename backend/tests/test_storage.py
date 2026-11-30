import asyncio
import json
from datetime import UTC, datetime

import httpx
from pydantic import SecretStr

from app.core.config import Settings
from app.main import create_app
from app.news.models import Source


def test_collection_persists_and_existing_articles_survive_a_new_app():
    source = Source(
        id="tech", name="Tech", feed_url="https://tech.example/rss",
        website_url="https://tech.example/", category="ai-technology",
    )
    settings = Settings(
        _env_file=None, news_sources=[source], supabase_url="https://project.example",
        supabase_publishable_key="test-publishable", supabase_service_role_key=SecretStr("sb_secret_test"),
    )
    database = {"articles": [], "sources": [], "finished": None}
    calls = {"rss": 0, "search": 0, "write": 0}
    analysis_available = True

    def db_handler(request):
        assert request.headers["apikey"] == "sb_secret_test"
        assert "authorization" not in request.headers
        path = request.url.path.removeprefix("/rest/v1/")
        if path == "collection_runs":
            return httpx.Response(200, json=[{"finished_at": database["finished"]}] if database["finished"] else [])
        if path == "rpc/store_collection":
            assert request.method == "POST"
            body = json.loads(request.content)
            database.update(articles=body["articles"], sources=body["sources"], finished=body["finished"])
            calls["write"] += 1
            assert body["manual"] is False
            assert body["articles"][0]["source_id"] == "tech"
            assert body["articles"][0]["canonical_url"] == "//tech.example/story"
            assert datetime.fromisoformat(body["started"]).tzinfo == UTC
            return httpx.Response(200, json=1)
        if path == "news_sources":
            return httpx.Response(200, json=database["sources"])
        if path == "current_article_analysis":
            if not analysis_available:
                return httpx.Response(503)
            return httpx.Response(200, json=[{
                "article_id": database["articles"][0]["id"], "status": "summarized",
                "summary": "Verified public brief", "tags": ["model"],
                "updated_at": database["finished"], "metadata": {"importance": 87, "technical": {
                    "explanation": "Saved explanation", "citations": [], "updated_at": database["finished"],
                }},
            }])
        if path == "rpc/list_news_articles":
            calls["search"] += 1
            assert json.loads(request.content) == {
                "topic": "ai-technology", "query": "AI", "oldest": True, "page_number": 1, "page_size": 3,
            }
            return httpx.Response(200, json={"items": database["articles"], "total": len(database["articles"])})
        if path == "rpc/discover_news_articles":
            assert json.loads(request.content) == {
                "topic": None, "query": "AI", "ordering": "relevance", "page_number": 1, "page_size": 12,
                "publisher": "tech", "from_day": "2026-11-29", "through_day": None, "minimum_importance": 80,
            }
            return httpx.Response(200, json={"items": database["articles"], "total": len(database["articles"])})
        if path == "articles":
            return httpx.Response(200, json=[
                article for article in database["articles"] if request.url.params["id"] == f"eq.{article['id']}"
            ])
        raise AssertionError(path)

    def rss_handler(_):
        calls["rss"] += 1
        return httpx.Response(200, text="""
            <rss version="2.0"><channel><title>Mock</title><item>
            <title>AI Model release</title><link>https://tech.example/story?utm_source=rss</link>
            </item></channel></rss>
        """)

    def make_client():
        app = create_app(settings)
        app.state.news.transport = httpx.MockTransport(rss_handler)
        app.state.news.store.transport = httpx.MockTransport(db_handler)
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1")

    async def run():
        nonlocal analysis_available
        query = {"category": "ai-technology", "q": "AI", "sort": "oldest", "page_size": 3}
        async with make_client() as client:
            assert (await client.get("/api/news/sources")).json()[0]["state"] == "pending"
            response = await client.get("/api/news", params=query)
            assert response.status_code == 200
            assert response.json()["total"] == 1
            article = response.json()["items"][0]
            analysis = response.json()["analyses"][article["id"]]
            assert analysis["summary"] == "Verified public brief"
            assert analysis["importance"] == 87
            assert "technical" not in analysis
            detail = (await client.get(f"/api/news/{article['id']}")).json()
            assert detail["analysis"]["summary"] == analysis["summary"]
            assert detail["analysis"]["takeaways"] == []
            assert detail["explanations"]["technical"]["explanation"] == "Saved explanation"
            filtered = await client.get("/api/news", params={
                "q": "AI", "sort": "relevance", "source": "tech", "from_date": "2026-11-29", "importance": 80,
            })
            assert filtered.json()["items"] == [article]
            assert (await client.get("/api/news", params=query)).json()["items"] == [article]
            assert calls == {"rss": 1, "search": 1, "write": 1}
            analysis_available = False
            fallback = await client.get("/api/news", params=query)
            assert fallback.status_code == 200
            assert fallback.json()["analyses"] == {}

        async with make_client() as client:
            status = (await client.get("/api/news/sources")).json()[0]
            assert status["state"] == "ok"
            assert status["checked_at"]
            response = await client.get(f"/api/news/{article['id']}")
            assert response.json() == article
            assert calls == {"rss": 1, "search": 1, "write": 1}

    asyncio.run(run())

