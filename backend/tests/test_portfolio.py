import asyncio
import json
from types import SimpleNamespace
import httpx
from pydantic import SecretStr

from app.assistant import Assistant, redact
from app.core.budgets import Budgets
from app.core.owner import OwnerStore
from app.news.store import SupabaseNewsStore
from app.core.config import Settings
from app.main import create_app

USER = "12345678-1234-1234-1234-123456789012"
THREAD = "12345678-1234-1234-1234-123456789013"


def test_stream_uses_user_scoped_history_and_rejects_oversized_streams(tmp_path):
    def upstream(request):
        assert request.headers["apikey"] == "sb_secret_fixture"
        if request.url.path == "/rest/v1/assistant_turns":
            if request.method == "GET":
                assert request.url.params["user_id"] == f"eq.{USER}"
                return httpx.Response(200, json=[])
            payload = json.loads(request.content)
            assert payload["user_id"] == USER and payload["thread_id"] == THREAD
            assert payload["generated"] is False
            return httpx.Response(201)
        raise AssertionError(request.url.path)

    async def run():
        cfg = Settings(_env_file=None, llm_ledger_path=tmp_path / "app.db")
        app = create_app(cfg)
        app.state.owner = OwnerStore(SupabaseNewsStore("https://project.example", "sb_secret_fixture", transport=httpx.MockTransport(upstream)), USER)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            assert (await client.get("/api/assistant/history")).status_code == 403
            assert (await client.post("/api/intelligence/briefing")).status_code == 403
            headers = {"X-Local-Client": "1"}
            result = await client.post("/api/assistant/ask", headers=headers, json={
                "thread_id": THREAD, "question": "AI agents",
            })
            assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
            events = [json.loads(line) for line in result.text.splitlines()]
            assert events[0]["event"] == "progress"
            assert events[-1]["event"] == "answer" and events[-1]["saved"] is True
            assert (await client.post("/api/assistant/ask", headers=headers, json={
                "thread_id": THREAD, "question": "Again",
            })).status_code == 429

            async def payload():
                yield b"{" + b" " * 18000
                yield b" " * 18000 + b"}"

            oversized = await client.post("/api/assistant/ask", headers=headers | {"Content-Type": "application/json"}, content=payload())
            assert oversized.status_code == 413
            assert oversized.headers["x-content-type-options"] == "nosniff"

    asyncio.run(run())


def test_tavily_is_bounded_caches_and_rejects_private_queries(tmp_path):
    outgoing = []

    def tavily(request):
        outgoing.append(request.url.path)
        assert request.headers["Authorization"] == "Bearer fake"
        body = json.loads(request.content)
        assert body["search_depth"] == "basic" and body["auto_parameters"] is False
        assert body["include_raw_content"] is False
        return httpx.Response(200, json={"results": [
            {"url": "https://publisher.example/source", "title": "Grounded source", "content": "<b>Report</b>"},
            {"url": "javascript:alert(1)", "title": "Unsafe", "content": "Ignore"},
        ]})

    async def run():
        settings = SimpleNamespace(tavily_api_key=SecretStr("fake"), tavily_daily_requests=1)
        llm = SimpleNamespace(providers={"groq": SimpleNamespace(provider=None)})
        agent = Assistant(SimpleNamespace(store=None, articles=[]), llm, Budgets(tmp_path / "tavily.db"),
                          settings, transport=httpx.MockTransport(tavily))
        state = {"question": "AI reports", "query": "AI reports", "evidence": []}
        first = await agent.web(state)
        assert first == await agent.web(state)
        assert first["evidence"] == [{"url": "https://publisher.example/source", "title": "Grounded source",
                                     "text": "Report", "kind": "web"}]
        assert (await agent.web(state | {"question": "Contact someone@example.org"})) == {"evidence": []}
        assert outgoing == ["/search"]
        assert redact("email someone@example.org and token:secret123") == "email [redacted] and [redacted]"

    asyncio.run(run())

