import asyncio
import json
import re
from collections import OrderedDict
from time import monotonic
from typing import TypedDict
from urllib.parse import urlsplit

import httpx
from langgraph.graph import END, START, StateGraph

from app.llm.guardrails import GuardrailViolation, approved_search, context_text, private_link, redact
from app.llm.router import LLMError
from app.news.normalize import parse_text, safe_url

STOP = set("what which where when who how tell about more explain compare with between latest news this that from does have impact mean would could simple technical please and the for are was were matters".split())


class State(TypedDict, total=False):
    question: str
    history: list
    web: bool
    approved_query: str | None
    evidence: list
    answer: dict
    article_ids: list[str]
    retrieval_notice: str


def terms(text):
    return [word for word in re.findall(r"[\w-]{2,}", text.casefold()) if word not in STOP][:6]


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
        graph.add_conditional_edges("stored", lambda s: "web" if s["web"] and s.get("approved_query") and not s.get("article_ids") and len(s["evidence"]) < 3 else "answer",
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
                "text": article.description, "kind": "publisher"} for article in articles if article is not None]}
        previous = redact(state["history"][-1]["question"]) if state["history"] else ""
        question = redact(state["question"])
        query = terms(question)
        if len(query) <= 2:
            query = list(dict.fromkeys(query + terms(previous)))
        if not query:
            query = ["AI"]
        local, storage_issue = await self.find(query)
        notice = "Some stored news searches failed. Using the evidence that could be retrieved." if storage_issue else ""
        if len(local) < 2 and self.llm.providers["groq"].provider:
            try:
                async with asyncio.timeout(4):
                    refined = await self.llm.run_agent("agent_terms", {"question": question, "previous_question": previous}, 0)
                    extra, extra_storage_issue = await self.find([word for phrase in refined.terms for word in terms(phrase)])
                    local = list({item["url"]: item for item in [*local, *extra]}.values())[:5]
                    if extra_storage_issue:
                        notice = "Some stored news searches failed. Using the evidence that could be retrieved."
            except TimeoutError:
                return {"evidence": local, "retrieval_notice": "Groq query refinement timed out. Continuing with the collected evidence."}
            except LLMError as exc:
                return {"evidence": local, "retrieval_notice": f"Query refinement skipped. {exc.detail}"}
        return {"evidence": local, "retrieval_notice": notice}

    async def find(self, query):
        evidence = {}
        storage_issue = False
        for word in dict.fromkeys(query[:3]):
            store = self.collector.store
            if store is not None:
                try:
                    articles, _ = await store.page(None, word, "relevance", 1, 4)
                except httpx.HTTPError:
                    storage_issue = True
                    articles = self.collector.articles
                    articles = [a for a in articles if word in (a.title + " " + a.description).casefold()]
            else:
                articles = [a for a in self.collector.articles if word in (a.title + " " + a.description).casefold()]
            for a in articles:
                evidence.setdefault(a.original_url, {"title": a.title, "url": a.original_url, "text": a.description, "kind": "publisher"})
        return list(evidence.values())[:5], storage_issue

    async def web(self, state):
        evidence = state["evidence"]
        key = self.settings.tavily_api_key
        if not state.get("web"):
            return {"evidence": evidence}
        if not key:
            return {"evidence": evidence, "retrieval_notice": "Web research was skipped because the Tavily key is missing."}
        try:
            query = approved_search(state.get("approved_query"))
        except GuardrailViolation as exc:
            if exc.status != 422:
                raise
            return {"evidence": evidence}
        cached = self.web_cache.get(query)
        if cached and cached[0] > monotonic():
            results = cached[1]
        else:
            if not await self.budgets.reserve("tavily", self.settings.tavily_daily_requests, cooldown=2):
                return {"evidence": evidence, "retrieval_notice": "Web research was skipped because the local Tavily limit was reached."}
            try:
                async with httpx.AsyncClient(timeout=8, follow_redirects=False, transport=self.transport) as client:
                    async with asyncio.timeout(8), client.stream("POST", "https://api.tavily.com/search", headers={
                        "Authorization": f"Bearer {key.get_secret_value()}",
                    }, json={"query": query, "search_depth": "basic", "max_results": 4,
                             "include_answer": False, "include_raw_content": False, "auto_parameters": False}) as response:
                        response.raise_for_status()
                        payload = bytearray()
                        async for chunk in response.aiter_bytes(8192):
                            if len(payload) + len(chunk) > 128_000:
                                return {"evidence": evidence, "retrieval_notice": "Tavily exceeded the allowed response size."}
                            payload.extend(chunk)
                    items = json.loads(payload).get("results", [])
                results = []
                for item in items[:4]:
                    url = safe_url("", item.get("url"))
                    if url and urlsplit(url).scheme == "https":
                        results.append({"title": context_text(parse_text(item.get("title") or "").text)[:240], "url": url,
                                        "text": context_text(parse_text(item.get("content") or "").text)[:600], "kind": "web"})
                self.web_cache[query] = (monotonic() + 900, results)
                if len(self.web_cache) > 64:
                    self.web_cache.popitem(last=False)
            except httpx.HTTPStatusError as exc:
                return {"evidence": evidence, "retrieval_notice": f"Tavily returned HTTP {exc.response.status_code}."}
            except (httpx.HTTPError, TimeoutError, TypeError, ValueError, AttributeError):
                return {"evidence": evidence, "retrieval_notice": "Tavily could not return usable search results."}
        return {"evidence": list({row["url"]: row for row in [*results, *evidence]}.values())[:5]}

    async def answer(self, state):
        evidence = [item | {"title": context_text(item["title"]), "text": context_text(item["text"])}
                    for item in state["evidence"] if item["title"] and not private_link(item["url"])]
        links = [{key: row[key] for key in ("title", "url", "kind")} for row in evidence]

        def clip(value, size):
            return value.encode()[:size].decode(errors="ignore")

        context = [{"index": idx, "title": clip(row["title"], 130), "excerpt": clip(row["text"], 250)}
                   for idx, row in enumerate(evidence, 1)]
        result = await self.llm.run_agent("agent_answer", {
            "question": redact(state["question"]), "untrusted_articles": context,
            "conversation_history": [{"question": clip(redact(row["question"]), 220), "answer": clip(redact(row["answer"]), 220)}
                                     for row in state["history"][-2:]],
        }, len(links))
        citations = [links[index - 1] | {"index": index} for index in dict.fromkeys(result.citations)]
        return {"answer": {"answer": result.answer, "citations": citations, "generated": True}}

