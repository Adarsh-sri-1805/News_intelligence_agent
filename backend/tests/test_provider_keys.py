import asyncio
import json

import httpx

from app.core.config import Settings
from app.llm.providers import Completion
from app.main import create_app

LOCAL = {"X-Local-Client": "1"}


def test_provider_keys_are_write_only_and_activate_immediately(tmp_path):
    async def run():
        path = tmp_path / "provider-keys.json"
        settings = Settings(_env_file=None, provider_keys_path=path)
        app = create_app(settings)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            assert (await client.put("/api/admin/provider-keys", json={"gemini": "secret-value"})).status_code == 403
            result = await client.put("/api/admin/provider-keys", headers=LOCAL, json={"gemini": "secret-value"})
            assert result.json()["gemini"] is True
            assert "secret-value" not in result.text
            assert app.state.llm.providers["gemini"].provider.key == "secret-value"
            assert json.loads(path.read_text()) == {"gemini": "secret-value"}
            invalid = await client.put("/api/admin/provider-keys", headers=LOCAL, json={"groq": "bad secret"})
            assert invalid.status_code == 422 and "bad secret" not in invalid.text
            assert "secret-value" not in (await client.get("/api/admin/provider-keys", headers=LOCAL)).text

    asyncio.run(run())


def test_assistant_can_send_when_history_is_unavailable(tmp_path):
    class Gemini:
        async def generate(self, *args):
            return Completion('{"answer":"Which AI news topic would you like to explore?","citations":[]}', None)

    async def run():
        app = create_app(Settings(_env_file=None, llm_ledger_path=tmp_path / "usage.sqlite"))
        app.state.llm.providers["gemini"].provider = Gemini()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            assert (await client.get("/api/assistant/history", headers=LOCAL)).status_code == 503
            result = await client.post("/api/assistant/ask", headers=LOCAL, json={
                "thread_id": "00000000-0000-4000-8000-000000000001", "question": "AI news",
            })
            events = [json.loads(line) for line in result.text.splitlines()]
            assert result.status_code == 200 and events[-1]["event"] == "answer"
            assert events[-1]["saved"] is False

    asyncio.run(run())

