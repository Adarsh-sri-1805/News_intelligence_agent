import asyncio
import re
from collections import OrderedDict
from contextlib import suppress
from time import monotonic
from typing import TypedDict
from urllib.parse import urlsplit

import httpx
from langgraph.graph import END, START, StateGraph

from app.llm.router import LLMError
from app.news.normalize import parse_text, safe_url

STOP = set("what which where when who how tell about more explain compare with between latest news this that from does have impact mean would could simple technical please and the for are was were matters".split())
PRIVATE = re.compile(r"@|https?://|\b(?:password|secret|token|address|phone|credential|api[ -]?key)\b|\d{6,}", re.I)
PRIVATE_VALUE = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|https?://\S+|(?:bearer\s+|(?:password|token|api[ -]?key)\s*[:=]\s*)\S+", re.I)
INLINE_CITATION = re.compile(r"\[(\d{1,3})\]")


class State(TypedDict, total=False):
    question: str
    history: list
    web: bool
    query: str
    evidence: list
    answer: dict
    article_ids: list[str]


def terms(text):
    return [word for word in re.findall(r"[\w-]{2,}", text.casefold()) if word not in STOP][:6]


def redact(text):
    return PRIVATE_VALUE.sub("[redacted]", text)


class Assistant:
    def __init__(self, collector, llm, budgets, settings, *, transport=None):
        self.collector, self.llm, self.budgets, self.settings = collector, llm, budgets, settings
        self.transport = transport
        self.web_cache = OrderedDict()
        graph = StateGraph(State)
        graph.add_node("stored", self.stored)
        graph.add_node("web", self.web)
        graph.add_node("answer", self.answer)
        graph.add_edge(START, "stored")
        graph.add_conditional_edges("stored", lambda s: "web" if s["web"] and not s.get("article_ids") and len(s["evidence"]) < 3 else "answer",
                                   {"web": "web", "answer": "answer"})
        graph.add_edge("web", "answer")
        graph.add_edge("answer", END)
        self.graph = graph.compile()

    async def stored(self, state):
        ids = list(dict.fromkeys(state.get("article_ids", [])))
        if ids:
            if self.collector.store is not None:
                articles = await asyncio.gather(*(self.collector.store.article(article_id) for article_id in ids))
            else:
                by_id = {article.id: article for article in self.collector.articles}
                articles = [by_id.get(article_id) for article_id in ids]
            return {"evidence": [{"title": article.title, "url": article.original_url,
                "text": article.description, "kind": "publisher"} for article in articles if article is not None],
                "query": " ".join(terms(state["question"]) or ["AI news"])}
        previous = redact(state["history"][-1]["question"]) if state["history"] else ""
        question = redact(state["question"])
        query = terms(question)
        if len(query) <= 2:
            query = list(dict.fromkeys(query + terms(previous)))
        if not query:
            query = ["AI"]
        local = await self.find(query)
        if len(local) < 2 and self.llm.providers["groq"].provider:
            try:
                refined = await self.llm.run_agent("agent_terms", {"question": question, "previous_question": previous}, 0)
                local = await self.find([word for phrase in refined.terms for word in terms(phrase)]) or local
            except LLMError:
                pass
        return {"evidence": local, "query": " ".join(terms(state["question"]) or ["AI news"])}

    async def find(self, query):
        evidence = {}
        for word in dict.fromkeys(query[:3]):
            store = self.collector.store
            if store is not None:
                try:
                    articles, _ = await store.page(None, word, "relevance", 1, 4)
                except httpx.HTTPError:
                    continue
            else:
                articles = [a for a in self.collector.articles if word in (a.title + " " + a.description).casefold()]
            for a in articles:
                evidence.setdefault(a.original_url, {"title": a.title, "url": a.original_url, "text": a.description, "kind": "publisher"})
        return list(evidence.values())[:5]

    async def web(self, state):
        evidence = state["evidence"]
        key = self.settings.tavily_api_key
        query = state["query"]
        if not key or PRIVATE.search(state["question"]):
            return {"evidence": evidence}
        cached = self.web_cache.get(query)
        if cached and cached[0] > monotonic():
            results = cached[1]
        else:
            if not await self.budgets.reserve("tavily", self.settings.tavily_daily_requests, cooldown=2):
                return {"evidence": evidence}
            try:
                async with httpx.AsyncClient(timeout=8, follow_redirects=False, transport=self.transport) as client:
                    response = await client.post("https://api.tavily.com/search", headers={
                        "Authorization": f"Bearer {key.get_secret_value()}",
                    }, json={"query": query[:180], "search_depth": "basic", "max_results": 4,
                             "include_answer": False, "include_raw_content": False, "auto_parameters": False})
                    response.raise_for_status()
                    items = response.json().get("results", [])
                results = []
                for item in items[:4]:
                    url = safe_url("", item.get("url"))
                    if url and urlsplit(url).scheme == "https":
                        results.append({"title": parse_text(item.get("title") or "").text[:240], "url": url,
                                        "text": parse_text(item.get("content") or "").text[:600], "kind": "web"})
                self.web_cache[query] = (monotonic() + 900, results)
                if len(self.web_cache) > 64:
                    self.web_cache.popitem(last=False)
            except (httpx.HTTPError, TypeError, ValueError, AttributeError):
                return {"evidence": evidence}
        return {"evidence": list({row["url"]: row for row in [*results, *evidence]}.values())[:5]}

    async def answer(self, state):
        evidence = [item for item in state["evidence"] if item["title"]]
        links = [{key: row[key] for key in ("title", "url", "kind")} for row in evidence]
        if evidence:
            def clip(value, size):
                return value.encode()[:size].decode(errors="ignore")
            context = [{"index": idx, "title": clip(row["title"], 130), "excerpt": clip(row["text"], 250)}
                       for idx, row in enumerate(evidence, 1)]
            with suppress(LLMError):
                result = await self.llm.run_agent("agent_answer", {
                    "question": redact(state["question"]), "untrusted_articles": context,
                    "conversation_history": [{"question": clip(redact(row["question"]), 220), "answer": clip(redact(row["answer"]), 220)}
                                             for row in state["history"][-2:]],
                }, len(links))
                inline = {int(index) for index in INLINE_CITATION.findall(result.answer)}
                if inline <= set(result.citations) and not re.search(r"https?://", result.answer, re.I):
                    citations = [links[index - 1] | {"index": index} for index in dict.fromkeys(result.citations)]
                    return {"answer": {"answer": result.answer, "citations": citations, "generated": True}}
        return {"answer": {"answer": "AI synthesis is unavailable. These sources may help." if links
                           else "No matching evidence was found. Try a more specific topic or allow web research.",
                           "citations": links, "generated": False}}

