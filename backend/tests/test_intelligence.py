import asyncio
from types import SimpleNamespace

import httpx

from app.intelligence import Intelligence, arxiv_records, tracking


def test_source_records_caching_and_tracker():
    calls = []
    cve_id = "CVE-2026-9999"

    class Budget:
        async def reserve(self, scope, limit, **kwargs):
            return True

    def handler(request):
        calls.append(request.url.host)
        if request.url.host.startswith("services.nvd"):
            assert request.url.params["cveId"] == cve_id
            return httpx.Response(200, json={"vulnerabilities": [{"cve": {"id": cve_id,
                "metrics": {"cvssMetricV31": [{"type": "Primary", "source": "nvd", "cvssData": {"baseScore": 9.1}}],
                }, "configurations": [{"nodes": [{"cpeMatch": [
                    {"vulnerable": True, "criteria": "cpe:2.3:a:vendor:system:*", "versionEndExcluding": "2.0"}
                ]}]}]}}]})
        return httpx.Response(200, json={"vulnerabilities": [{"cveID": cve_id, "product": "Ollama",
                                                             "requiredAction": "Apply the vendor update."}]})

    async def run():
        service = Intelligence(Budget(), SimpleNamespace(nvd_api_key=None, nvd_daily_requests=1, cisa_daily_requests=1),
                               transport=httpx.MockTransport(handler))
        first = await service.vulnerabilities(cve_id)
        row = first["items"][0]
        assert row["known_exploited"] and row["rating"]["score"] == 9.1
        assert row["systems"] == ["vendor system <2.0"]
        assert row["mitigation"] == "Apply the vendor update."
        assert await service.vulnerabilities(cve_id) == first
        assert len(calls) == 2

    asyncio.run(run())
    news = [SimpleNamespace(title="OpenAI releases GPT-4", description="", id="a", source="Publisher",
                            published_at=None, category="ai-technology")]
    assert "OpenAI" in tracking(news)["companies"] and "GPT-4" in tracking(news)["models"]


def test_arxiv_parser_ignores_non_publisher_urls():
    result = arxiv_records(b"""<feed xmlns="http://www.w3.org/2005/Atom">
    <entry><title>Paper title</title><link href="https://arxiv.org/abs/1234.5678"/><summary>Abstract</summary>
    <author><name>Author</name></author></entry>
    <entry><title>Other link</title><link href="https://somewhere.test/abs/123"/></entry></feed>""")
    assert len(result) == 1 and result[0]["authors"] == ["Author"]

