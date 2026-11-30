import asyncio
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core.owner import OwnerStore, get_owner, local_client
from app.llm.models import EvidenceId

router = APIRouter(prefix="/owner", tags=["local owner"], dependencies=[Depends(local_client)])
Owner = Annotated[OwnerStore, Depends(get_owner)]
ArticleId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
LibraryKind = Literal["bookmarks", "reading_history"]
Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=48)]


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BookmarkIds(StrictBody):
    ids: list[EvidenceId] = Field(max_length=50)


class Profile(StrictBody):
    display_name: str = Field(max_length=80)
    track_reading_history: bool


class PreferenceUpdate(StrictBody):
    topics: list[Term] | None = Field(None, max_length=12)
    companies: list[Term] | None = Field(None, max_length=12)
    news_alerts: bool | None = None
    briefing_length: Literal[3, 5, 8] | None = None


@router.get("/library/{kind}")
async def list_library(kind: LibraryKind, owner: Owner, offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
                       limit: Annotated[int, Query(ge=1, le=50)] = 21):
    time_column = "created_at" if kind == "bookmarks" else "read_at"
    return await owner.scoped("GET", kind, params={
        "select": "article_id,articles!inner(title,original_url,source)",
        "order": f"{time_column}.desc,article_id.asc", "offset": offset, "limit": limit,
    })


@router.post("/bookmarks/status")
async def bookmark_status(body: BookmarkIds, owner: Owner):
    if not body.ids:
        return []
    rows = await owner.scoped("GET", "bookmarks", params={
        "select": "article_id", "article_id": f"in.({','.join(body.ids)})",
    })
    return [row["article_id"] for row in rows]


@router.put("/bookmarks/{article_id}", status_code=204)
async def add_bookmark(article_id: ArticleId, owner: Owner):
    await owner.upsert("bookmarks", {"article_id": article_id}, ignore=True)


@router.delete("/library/{kind}/{article_id}", status_code=204)
async def remove_from_library(kind: LibraryKind, article_id: ArticleId, owner: Owner):
    await owner.scoped("DELETE", kind, params={"article_id": f"eq.{article_id}"})


@router.post("/history/{article_id}", status_code=204)
async def record_read(article_id: ArticleId, owner: Owner):
    await owner.operation("record_read", {"article_id": article_id})


@router.get("/preferences")
async def get_preferences(owner: Owner):
    prefs, profile = await asyncio.gather(
        owner.scoped("GET", "user_preferences", params={"select": "topics,companies,news_alerts,briefing_length,track_reading_history", "limit": 1}),
        owner.scoped("GET", "profiles", params={"select": "display_name", "limit": 1}),
    )
    return {"display_name": "", "topics": [], "companies": [], "news_alerts": False,
            "briefing_length": 5, "track_reading_history": True} | (prefs[0] if prefs else {}) | (profile[0] if profile else {})


@router.patch("/preferences", status_code=204)
async def save_preferences(body: PreferenceUpdate, owner: Owner):
    fields = body.model_dump(exclude_none=True)
    for group in (body.topics, body.companies):
        if group is not None and (len(",".join(group)) > 500 or any(not any(c.isalnum() for c in term) for term in group)):
            raise HTTPException(422, "Invalid follow list")
    if fields:
        await owner.upsert("user_preferences", fields)


@router.put("/profile", status_code=204)
async def save_profile(body: Profile, owner: Owner):
    await owner.operation("save_profile", body.model_dump())


@router.get("/alerts")
async def list_alerts(owner: Owner):
    return await owner.scoped("GET", "news_alerts", params={
        "select": "article_id,matched_term,created_at,read_at,articles!inner(title,source)",
        "order": "created_at.desc,article_id.asc", "limit": 30,
    })


@router.patch("/alerts/{article_id}", status_code=204)
async def mark_read(article_id: ArticleId, owner: Owner):
    await owner.scoped("PATCH", "news_alerts", params={"article_id": f"eq.{article_id}"},
                       json={"read_at": datetime.now(UTC).isoformat()})

