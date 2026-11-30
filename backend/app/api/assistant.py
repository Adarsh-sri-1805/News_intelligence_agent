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
from pydantic import BaseModel, ConfigDict, Field

from app.core.owner import OwnerStore, get_owner, local_client
from app.llm.models import EvidenceId

router = APIRouter(prefix="/assistant", tags=["assistant"], dependencies=[Depends(local_client)])
Owner = Annotated[OwnerStore, Depends(get_owner)]
FIELDS = "id,thread_id,question,answer,citations,generated,created_at"


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    thread_id: UUID
    question: str = Field(min_length=1, max_length=800)
    web: bool = False
    article_ids: list[EvidenceId] | None = Field(default=None, max_length=4)


@router.get("/history")
async def history(owner: Owner):
    return await owner.scoped("GET", "assistant_turns", params={
        "select": FIELDS, "order": "created_at.desc,id.desc", "limit": 80,
    })


@router.post("/ask")
async def ask(body: Question, request: Request):
    state = request.app.state
    owner = state.owner
    try:
        allowed = await state.budgets.reserve("assistant-turn", state.settings.assistant_daily_turns_per_user,
                                              owner.id if owner else "local", 5)
    except (OSError, sqlite3.Error):
        raise HTTPException(503, "Assistant budget unavailable") from None
    if not allowed:
        raise HTTPException(429, "Assistant request limit reached. Try again later.")
    thread = str(body.thread_id)
    rows = []
    if owner is not None:
        try:
            rows = await owner.scoped("GET", "assistant_turns", params={
                "thread_id": f"eq.{thread}", "select": "question,answer,article_ids",
                "order": "created_at.desc,id.desc", "limit": 4,
            })
        except httpx.HTTPError:
            pass
    previous_ids = (rows[0].get("article_ids") or []) if rows else []
    article_ids = body.article_ids if body.article_ids is not None else [
        id for id in previous_ids[:4] if re.fullmatch(r"[a-f0-9]{32}", id)
    ]

    def event(kind, **data):
        return json.dumps({"event": kind, **data}) + "\n"

    async def events():
        yield event("progress", message="Searching collected articles")
        try:
            with tracing_context(enabled=False):
                async with asyncio.timeout(85):
                    async for item in stream():
                        yield item
        except (TimeoutError, httpx.HTTPError, sqlite3.Error, OSError):
            yield event("error", message="Assistant temporarily unavailable.")

    async def stream():
        async for update in state.assistant.graph.astream({
            "question": body.question, "web": body.web, "history": list(reversed(rows)), "article_ids": article_ids,
        }, stream_mode="updates"):
            if "stored" in update:
                yield event("progress", message="Checking available evidence")
            if "web" in update:
                yield event("progress", message="Reviewing web results")
            if "answer" in update:
                result = update["answer"]["answer"]
                saved = False
                try:
                    if owner is not None:
                        await owner.store.request("POST", "assistant_turns", json={
                            "user_id": owner.id, "thread_id": thread, "question": body.question,
                            "article_ids": article_ids, **result,
                        })
                        saved = True
                except httpx.HTTPError:
                    pass
                yield event("answer", result=result, saved=saved)

    return StreamingResponse(events(), media_type="application/x-ndjson", headers={
        "Cache-Control": "no-store", "X-Accel-Buffering": "no",
    })

