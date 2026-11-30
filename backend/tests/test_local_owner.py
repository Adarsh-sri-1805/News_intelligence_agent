import asyncio
import json
from uuid import UUID

import httpx
from pydantic import SecretStr

from app.core.config import Settings
from app.main import create_app

OWNER = UUID("29000000-0000-0000-0000-000000000001")
OTHER = "29000000-0000-0000-0000-000000000002"
ARTICLE = "f" * 32
LOCAL = {"X-Local-Client": "1", "Origin": "http://127.0.0.1:5173"}


def test_owner_api_scopes_storage_and_rejects_nonlocal_access():
    calls = []

    def supabase(request):
        assert request.headers["apikey"] == "sb_secret_fixture"
        assert "authorization" not in request.headers
        calls.append(request.url.path)
        if request.url.path.endswith("/rpc/local_owner_operation"):
            payload = json.loads(request.content)
            assert payload["owner_id"] == str(OWNER)
            if payload["operation"] == "record_read":
                assert payload["payload"] == {"article_id": ARTICLE}
            return httpx.Response(200, json=[] if payload["operation"] == "personalized" else {"edition": "local fixture"})
        if request.method == "POST":
            assert json.loads(request.content)["user_id"] == str(OWNER)
            return httpx.Response(201)
        assert request.url.params["user_id"] == f"eq.{OWNER}"
        return httpx.Response(200, json=[]) if request.method == "GET" else httpx.Response(204)

    async def run():
        app = create_app(Settings(
            _env_file=None, local_owner_id=OWNER, supabase_url="https://fixture.example",
            supabase_service_role_key=SecretStr("sb_secret_fixture"),
        ))
        app.state.owner.store.transport = httpx.MockTransport(supabase)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            assert (await client.get("/api/owner/preferences", headers=LOCAL | {"Host": "attacker.example"})).status_code == 403
            assert (await client.get("/api/owner/preferences", headers=LOCAL | {"Origin": "https://attacker.example"})).status_code == 403
            assert (await client.get("/api/owner/preferences", headers={"X-Local-Client": "1", "Sec-Fetch-Site": "cross-site"})).status_code == 403
            assert (await client.get("/api/owner/preferences")).status_code == 403
            assert not calls

            bookmarks = await client.get(f"/api/owner/library/bookmarks?user_id={OTHER}", headers=LOCAL)
            assert bookmarks.json() == [] and bookmarks.headers["cache-control"] == "no-store"
            assert (await client.put(f"/api/owner/bookmarks/{ARTICLE}", headers=LOCAL)).status_code == 204
            assert (await client.delete(f"/api/owner/library/bookmarks/{ARTICLE}", headers=LOCAL)).status_code == 204
            assert (await client.post(f"/api/owner/history/{ARTICLE}", headers=LOCAL)).status_code == 204
            assert (await client.get("/api/owner/preferences", headers=LOCAL)).json()["briefing_length"] == 5
            assert (await client.patch("/api/owner/preferences", headers=LOCAL, json={"briefing_length": 3})).status_code == 204
            assert (await client.patch("/api/owner/preferences", headers=LOCAL, json={"user_id": OTHER})).status_code == 422
            assert (await client.get("/api/owner/alerts", headers=LOCAL)).json() == []
            assert (await client.patch(f"/api/owner/alerts/{ARTICLE}", headers=LOCAL)).status_code == 204
            assert (await client.get("/api/intelligence/personalized", headers=LOCAL)).json() == []
            assert (await client.post("/api/intelligence/briefing", headers=LOCAL)).status_code == 200

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=("192.0.2.10", 6000)), base_url="http://127.0.0.1",
        ) as remote:
            assert (await remote.get("/api/owner/preferences", headers=LOCAL)).status_code == 403

    asyncio.run(run())

