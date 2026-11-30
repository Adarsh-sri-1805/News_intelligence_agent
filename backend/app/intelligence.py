import asyncio
import re
from collections import OrderedDict
from datetime import UTC, datetime
from time import monotonic

import feedparser
import httpx

from app.news.normalize import parse_text, safe_url

NVD = "https://services.nvd.nist.gov/rest/json/cves/2.0"
KEV = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
ARXIV = "https://export.arxiv.org/api/query"
CISA_CATALOG = "https://www.cisa.gov/known-exploited-vulnerabilities-catalog"
CVE = re.compile(r"^CVE-\d{4}-\d{4,}$")
AI_KEV = re.compile(r"\b(?:ollama|langflow|langchain|open webui|anythingllm|comfyui|hugging face|pytorch|tensorflow|vllm|llamaindex)\b", re.I)

COMPANIES = {
    "OpenAI": r"openai|chatgpt", "Google DeepMind": r"google|deepmind|gemini",
    "Anthropic": r"anthropic|claude", "Microsoft": r"microsoft|copilot|azure",
    "Hugging Face": r"hugging face", "Meta": r"meta|llama", "NVIDIA": r"nvidia",
    "DeepSeek": r"deepseek", "Mistral AI": r"mistral",
}
MODELS = re.compile(r"\b(?:GPT(?:-\d[\w.-]*)?|Gemini(?:\s+\d[\w.-]*)?|Claude(?:\s+(?:Opus|Sonnet|Haiku)(?:\s+\d[\w.-]*)?)?|Llama(?:\s+\d[\w.-]*)?|DeepSeek(?:-[\w.-]+)?|Mistral(?:\s+(?:Large|Small|Medium)(?:\s+\d[\w.-]*)?)?)\b", re.I)
INCIDENT = re.compile(r"\b(?:breach(?:ed)?|exposed (?:data|records|credentials)|security incident|compromised|data leak(?:ed)?|ransomware)\b", re.I)


def plain(value, limit=800):
    return parse_text(value if isinstance(value, str) else "").text[:limit]


def recursive_matches(nodes):
    for node in nodes:
        yield from node.get("cpeMatch", [])
        yield from recursive_matches(node.get("nodes", []))
        yield from recursive_matches(node.get("children", []))


def nvd_records(data):
    rows = []
    for item in data.get("vulnerabilities", []):
        cve = item.get("cve", {})
        identifier = cve.get("id", "")
        if not CVE.fullmatch(identifier) or cve.get("vulnStatus") == "Rejected":
            continue
        description = next((d.get("value") for d in cve.get("descriptions", []) if d.get("lang") == "en"), "")
        metrics = cve.get("metrics", {})
        rating = None
        for group in ("cvssMetricV40", "cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
            candidates = sorted(metrics.get(group, []), key=lambda metric: metric.get("type") != "Primary")
            if candidates:
                metric = candidates[0]
                values = metric.get("cvssData", {})
                score = values.get("baseScore")
                if isinstance(score, (int, float)) and 0 <= score <= 10:
                    rating = {"score": score, "severity": values.get("baseSeverity") or metric.get("baseSeverity"),
                              "version": values.get("version"), "source": metric.get("source")}
                    break
        systems = []
        for entry in cve.get("affected", []):
            for item in entry.get("affectedData", []):
                versions = [v.get("version", "") for v in item.get("versions", []) if v.get("status") == "affected"]
                systems.append(plain(" ".join(str(x) for x in (item.get("vendor", ""), item.get("product", ""), ", ".join(versions[:6]))), 180))
        for match in recursive_matches([node for config in cve.get("configurations", []) for node in config.get("nodes", [])]):
            pieces = match.get("criteria", "").split(":")
            if match.get("vulnerable") and len(pieces) > 5:
                constraints = " ".join(label + str(match[key]) for key, label in (
                    ("versionStartIncluding", "≥"), ("versionStartExcluding", ">"),
                    ("versionEndIncluding", "≤"), ("versionEndExcluding", "<"),
                ) if key in match)
                systems.append(plain(" ".join(pieces[3:5] + ([pieces[5]] if pieces[5] not in {"*", "-"} else []) + [constraints]), 180))
        links = []
        for ref in cve.get("references", []):
            if set(ref.get("tags", [])) & {"Vendor Advisory", "Patch", "Mitigation"} and (url := safe_url("", ref.get("url"))):
                links.append(url)
        rows.append({
            "id": identifier, "description": plain(description), "published": cve.get("published"),
            "rating": rating, "systems": list(dict.fromkeys(filter(None, systems)))[:12],
            "advisories": list(dict.fromkeys(links))[:6], "mitigation": plain(cve.get("cisaRequiredAction") or cve.get("evaluatorSolution")),
            "known_exploited": bool(cve.get("cisaExploitAdd")), "url": f"https://nvd.nist.gov/vuln/detail/{identifier}",
        })
    return rows


def kev_records(data):
    return {row["cveID"]: {
        "cve": row["cveID"], "product": plain(row.get("product"), 100), "vendor": plain(row.get("vendorProject"), 100),
        "description": plain(row.get("shortDescription")), "action": plain(row.get("requiredAction")),
        "date": row.get("dateAdded"), "due": row.get("dueDate"), "url": CISA_CATALOG,
    } for row in data.get("vulnerabilities", []) if CVE.fullmatch(row.get("cveID", ""))}


def arxiv_records(content):
    parsed = feedparser.parse(content)
    if parsed.bozo and not parsed.entries:
        raise ValueError("Invalid Atom response")
    papers = []
    for entry in parsed.entries:
        url = safe_url("", entry.get("link"))
        if not url or url.split("/")[2].lower() not in {"arxiv.org", "www.arxiv.org"} or "/abs/" not in url:
            continue
        papers.append({"title": plain(entry.get("title"), 250), "url": url, "summary": plain(entry.get("summary"), 700),
                       "published": entry.get("published"), "authors": [plain(item.get("name"), 90) for item in entry.get("authors", [])[:8]]})
    return papers


class Intelligence:
    def __init__(self, budgets, settings, *, transport=None):
        self.budgets, self.settings, self.transport = budgets, settings, transport
        self.cache = OrderedDict()
        self.locks = {name: asyncio.Lock() for name in ("nvd", "cisa", "arxiv")}
        self.inflight = {}

    async def load(self, provider, key, url, parser, *, params=None, headers=None, cooldown=3, ttl=3600):
        cache_key = (provider, key)
        cached = self.cache.get(cache_key)
        if cached and monotonic() < cached[0]:
            self.cache.move_to_end(cache_key)
            return cached[1], "available"
        task = self.inflight.get(cache_key)
        if task is None:
            if sum(key[0] == provider for key in self.inflight) >= 4:
                return (cached[1], "stale") if cached else (None, "rate_limited")
            task = asyncio.create_task(self._load(provider, cache_key, url, parser, params, headers, cooldown, ttl))
            self.inflight[cache_key] = task

            def cleanup(finished):
                self.inflight.pop(cache_key, None)
                if not finished.cancelled():
                    finished.exception()

            task.add_done_callback(cleanup)
        return await asyncio.shield(task)

    async def _load(self, provider, cache_key, url, parser, params, headers, cooldown, ttl):
        async with self.locks[provider]:
            cached = self.cache.get(cache_key)
            if cached and monotonic() < cached[0]:
                self.cache.move_to_end(cache_key)
                return cached[1], "available"
            if not await self.budgets.reserve(provider, getattr(self.settings, f"{provider}_daily_requests"), cooldown=cooldown):
                return (cached[1], "stale") if cached else (None, "rate_limited")
            try:
                async with httpx.AsyncClient(timeout=10, follow_redirects=False, transport=self.transport) as client:
                    async with client.stream("GET", url, params=params, headers=headers) as response:
                        response.raise_for_status()
                        data = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(data) + len(chunk) > 8_000_000:
                                raise ValueError("Source response too large")
                            data += chunk
                result = parser(bytes(data))
                self.cache[cache_key] = (monotonic() + ttl, result)
                if len(self.cache) > 64:
                    self.cache.popitem(last=False)
                return result, "available"
            except (httpx.HTTPError, TypeError, ValueError, AttributeError, KeyError):
                return (cached[1], "stale") if cached else (None, "unavailable")

    async def vulnerabilities(self, query):
        import json
        key = self.settings.nvd_api_key
        params = {"resultsPerPage": 25}
        if CVE.fullmatch(query.upper()):
            params["cveId"] = query.upper()
        else:
            params["keywordSearch"] = query
            params["keywordExactMatch"] = ""
        (entries, nvd), (kev, cisa) = await asyncio.gather(
            self.load("nvd", query.casefold(), NVD, lambda data: nvd_records(json.loads(data)), params=params,
                      headers={"apiKey": key.get_secret_value()} if key else None, cooldown=6),
            self.load("cisa", "", KEV, lambda data: kev_records(json.loads(data)), ttl=21600),
        )
        rows = [(entry | {"known_exploited": True, "mitigation": (kev or {})[entry["id"]]["action"] or entry["mitigation"]})
                if entry["id"] in (kev or {}) else entry for entry in entries or []]
        selected = [row for row in (kev or {}).values() if row["cve"] == query.upper()
                    or AI_KEV.search(" ".join([row["product"], row["vendor"]]))]
        return {"items": rows, "kev": sorted(selected, key=lambda row: row["date"] or "", reverse=True)[:15],
                "nvd_status": nvd, "cisa_status": cisa}

    async def papers(self, query):
        normalized = " ".join(re.findall(r"[\w-]+", query))[:100]
        expression = "(cat:cs.AI OR cat:cs.LG OR cat:cs.CL)"
        if normalized:
            expression += f' AND all:"{normalized}"'
        items, status = await self.load("arxiv", normalized.casefold(), ARXIV, arxiv_records, params={
            "search_query": expression, "max_results": 12, "sortBy": "submittedDate", "sortOrder": "descending",
        }, ttl=3600)
        return {"items": items or [], "status": status}


def tracking(articles):
    models = {}
    companies = {}
    incidents = []
    for article in articles:
        title = article.title
        text = title + " " + article.description
        story = {"id": article.id, "title": title, "source": article.source, "published_at": article.published_at}
        if article.category == "ai-security" and INCIDENT.search(title):
            incidents.append(story)
        if article.category == "ai-technology":
            for label, aliases in COMPANIES.items():
                if re.search(r"\b(?:" + aliases + r")\b", text, re.I):
                    companies.setdefault(label, []).append(story)
            for match in dict.fromkeys(m.group(0).rstrip(".").upper() for m in MODELS.finditer(text)):
                models.setdefault(match, []).append(story)
    return {"companies": companies, "models": models, "incidents": incidents}

