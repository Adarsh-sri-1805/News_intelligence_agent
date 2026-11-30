import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response

from app.core.owner import local_client
from app.llm.pipeline_models import ExplanationDepth
from app.llm.router import LLMError
from app.pipeline.models import JobRun, StoredExplanation

router = APIRouter(prefix="/analysis", tags=["analysis"], dependencies=[Depends(local_client)])


def get_pipeline(request: Request):
    pipeline = request.app.state.pipeline
    if pipeline is None:
        raise HTTPException(503, "Analysis storage is unavailable")
    return pipeline


@router.get("/jobs", response_model=list[JobRun])
async def jobs(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return await get_pipeline(request).store.runs()


@router.post("/{article_id}/explanation", response_model=StoredExplanation)
async def explain(article_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")],
                  depth: ExplanationDepth, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        return await get_pipeline(request).explain(article_id, depth)
    except LLMError as exc:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else None
        raise HTTPException(exc.code, exc.detail, headers=headers) from None
    except (OSError, sqlite3.Error):
        raise HTTPException(503, "AI quota storage is unavailable") from None

