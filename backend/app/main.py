import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import SecretStr

from app.core.owner import OwnerStore
from app.core.budgets import Budgets
from app.assistant import Assistant
from app.api.assistant import router as assistant_router
from app.api.docs import router as docs_router
from app.api.intelligence import router as intelligence_router
from app.intelligence import Intelligence
from app.api.health import router as health_router
from app.api.llm import router as llm_router
from app.api.news import router as news_router
from app.api.pipeline import router as pipeline_router
from app.api.owner import router as owner_router
from app.api.provider_keys import load_keys, router as provider_keys_router
from app.core.config import Settings
from app.core.http import HTTPGuards
from app.llm.guardrails import GuardrailViolation
from app.llm.router import LLMRouter
from app.news.collector import NewsCollector
from app.news.store import SupabaseNewsStore
from app.pipeline.service import AnalysisPipeline
from app.pipeline.store import PipelineStore


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is None:
        settings = Settings()
        try:
            saved_keys = load_keys(settings.provider_keys_path)
        except (OSError, ValueError, TypeError):
            saved_keys = {}
        for name, value in saved_keys.items():
            setattr(settings, f"{name}_api_key", SecretStr(value))
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        scheduler = None
        if settings.pipeline_enabled and app.state.pipeline is not None:
            from apscheduler.schedulers.asyncio import AsyncIOScheduler

            scheduler = AsyncIOScheduler(timezone=UTC)
            scheduler.add_job(
                app.state.pipeline.tick, "interval", id="news-analysis", minutes=settings.pipeline_interval_minutes,
                max_instances=1, coalesce=True, next_run_time=datetime.now(UTC),
            )
            scheduler.start()
        try:
            yield
        finally:
            if scheduler:
                scheduler.shutdown(wait=False)

    app = FastAPI(
        title="News Intelligence API", version="0.1.0", lifespan=lifespan, docs_url=None,
        servers=[{"url": "/"}], root_path_in_servers=False,
    )
    app.state.settings = settings
    app.state.provider_key_lock = asyncio.Lock()
    app.state.budgets = Budgets(settings.llm_ledger_path)
    app.state.intelligence = Intelligence(app.state.budgets, settings)
    app.state.llm = LLMRouter(settings)
    store = None
    app.state.owner = None
    if settings.supabase_service_role_key:
        store = SupabaseNewsStore(settings.supabase_url, settings.supabase_service_role_key.get_secret_value())
        if settings.local_owner_id:
            app.state.owner = OwnerStore(store, settings.local_owner_id)
    app.state.news = NewsCollector(
        settings.news_sources,
        ttl=settings.news_cache_seconds,
        concurrency=settings.news_concurrency,
        timeout=settings.news_timeout_seconds,
        refresh_interval=settings.news_refresh_interval_seconds,
        store=store,
    )
    app.state.pipeline = AnalysisPipeline(app.state.news, app.state.llm, PipelineStore(store), settings) if store is not None else None
    app.state.assistant = Assistant(app.state.news, app.state.llm, app.state.budgets, settings)

    @app.exception_handler(httpx.HTTPError)
    async def database_unavailable(request: Request, exc: httpx.HTTPError):
        return JSONResponse(status_code=503, content={"detail": "The upstream service is unavailable"})

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": "The request does not match the required format."})

    @app.exception_handler(GuardrailViolation)
    async def blocked_by_guardrails(request: Request, exc: GuardrailViolation):
        return JSONResponse(status_code=exc.status, content={"detail": exc.message})

    app.add_middleware(HTTPGuards, origins=settings.cors_origins)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Accept", "Content-Type", "X-Local-Client"],
        expose_headers=["Retry-After"],
    )
    app.include_router(docs_router)
    app.include_router(health_router, prefix="/api")
    app.include_router(news_router, prefix="/api")
    app.include_router(llm_router, prefix="/api")
    app.include_router(pipeline_router, prefix="/api")
    app.include_router(assistant_router, prefix="/api")
    app.include_router(intelligence_router, prefix="/api")
    app.include_router(owner_router, prefix="/api")
    app.include_router(provider_keys_router, prefix="/api")
    return app


app = create_app()

