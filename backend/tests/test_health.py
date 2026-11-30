import asyncio

import httpx

from app.core.config import Settings
from app.main import create_app


def test_health_reports_process_status_without_caching():
    async def request_health():
        transport = httpx.ASGITransport(app=create_app(Settings(_env_file=None)))
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            return await client.get("/api/health")

    response = asyncio.run(request_health())
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["cache-control"] == "no-store"


def test_cors_only_allows_configured_origins():
    origin = "http://localhost:5173"
    settings = Settings(_env_file=None, cors_origins=[origin])
    async def request_from_both_origins():
        transport = httpx.ASGITransport(app=create_app(settings))
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            allowed = await client.get("/api/health", headers={"Origin": origin})
            denied = await client.get("/api/health", headers={"Origin": "https://example.org"})
            return allowed, denied

    allowed, denied = asyncio.run(request_from_both_origins())
    assert allowed.headers["access-control-allow-origin"] == origin
    assert "access-control-allow-origin" not in denied.headers

