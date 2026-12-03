import asyncio
import json
import re
import sqlite3
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints

from app.core.owner import OwnerStore, get_owner, local_client
from app.llm import guardrails
from app.llm.models import EvidenceId
from app.llm.router import LLMError

router = APIRouter(prefix="/assistant", tags=["assistant"], dependencies=[Depends(local_client)])
Owner = Annotated[OwnerStore, Depends(get_owner)]
FIELDS = "id,thread_id,question,answer,citations,generated,created_at"


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    thread_id: UUID
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]
    web: bool = False
    approved_query: SecretStr | None = None
    article_ids: list[EvidenceId] | None = Field(default=None, max_length=4)


@router.get("/history")
async def history(owner: Owner):
    rows = await owner.scoped("GET", "assistant_turns", params={
        "select": FIELDS, "order": "created_at.desc,id.desc", "limit": 80,
    })
    return [row | {
        "question": guardrails.context_text(row["question"]),
        "answer": guardrails.context_text(row["answer"]),
        "citations": [cite | {"title": guardrails.context_text(cite["title"])}
                      for cite in row["citations"] if not guardrails.private_link(cite["url"])],
    } for row in rows]


@router.post("/ask")
async def ask(body: Question, request: Request):
    state = request.app.state
    owner = state.owner
    try:
        question = guardrails.input_text(body.question)
        approved_query = (
            guardrails.approved_search(body.approved_query.get_secret_value())
            if body.web and body.approved_query is not None else None
        )
    except guardrails.GuardrailViolation as exc:
        raise HTTPException(exc.status, exc.message) from None
    if body.web and approved_query is None:
        raise HTTPException(422, "Approve the exact outbound search query before using web research.")
    try:
        allowed = await state.budgets.reserve("assistant-turn", state.settings.assistant_daily_turns_per_user,
                                              owner.id if owner else "local", 5)
    except (OSError, sqlite3.Error):
        raise HTTPException(503, "Assistant budget unavailable") from None
    if not allowed:
        raise HTTPException(429, "Assistant request limit reached. Try again later.")
    thread = str(body.thread_id)
    rows = []
    history_unavailable = False
    if owner is not None:
        try:
            rows = await owner.scoped("GET", "assistant_turns", params={
                "thread_id": f"eq.{thread}", "select": "question,answer,article_ids",
                "order": "created_at.desc,id.desc", "limit": 4,
            })
        except httpx.HTTPError:
            history_unavailable = True
    previous_ids = (rows[0].get("article_ids") or []) if rows else []
    article_ids = body.article_ids if body.article_ids is not None else [
        id for id in previous_ids[:4] if re.fullmatch(r"[a-f0-9]{32}", id)
    ]

    def event(kind, **data):
        return json.dumps({"event": kind, **data}) + "\n"

    async def events():
        yield event("progress", message="Searching collected articles")
        if history_unavailable:
            yield event("notice", message="Conversation history is unavailable for this request.")
        try:
            with tracing_context(enabled=False):
                async with asyncio.timeout(110):
                    async for item in stream():
                        yield item
        except guardrails.GuardrailViolation as exc:
            yield event("error", message=exc.message)
        except LLMError as exc:
            yield event("error", message=exc.detail, status=exc.code, retry_after=exc.retry_after)
        except TimeoutError:
            yield event("error", message="The assistant reached its deadline before Gemini returned an answer.")
        except httpx.HTTPError:
            yield event("error", message="The assistant could not load the requested evidence.")
        except (sqlite3.Error, OSError):
            yield event("error", message="The assistant could not access its local usage ledger.")

    async def stream():
        async for update in state.assistant.graph.astream({
            "question": question, "web": body.web, "approved_query": approved_query,
            "history": list(reversed(rows)), "article_ids": article_ids,
        }, stream_mode="updates"):
            if "stored" in update:
                if notice := update["stored"].get("retrieval_notice"):
                    yield event("notice", message=notice)
                yield event("progress", message="Checking available evidence")
            if "web" in update:
                if notice := update["web"].get("retrieval_notice"):
                    yield event("notice", message=notice)
                yield event("progress", message="Reviewing web results")
            if "answer" in update:
                result = update["answer"]["answer"]
                saved = False
                try:
                    if owner is not None:
                        await owner.store.request("POST", "assistant_turns", json={
                            "user_id": owner.id, "thread_id": thread, "question": question,
                            "article_ids": article_ids, **result,
                        })
                        saved = True
                except httpx.HTTPError:
                    pass
                yield event("answer", result=result, saved=saved, question=question)

    return StreamingResponse(events(), media_type="application/x-ndjson", headers={
        "Cache-Control": "no-store", "X-Accel-Buffering": "no",
    })

