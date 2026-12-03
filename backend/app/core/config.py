from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import Field, HttpUrl, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.llm.config import Quota
from app.news.models import Source
from app.news.sources import DEFAULT_SOURCES


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    app_env: Literal["development", "test", "production"] = "development"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    supabase_url: str = ""
    local_owner_id: UUID | None = None
    supabase_service_role_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    gemini_model: Literal["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"] = "gemini-3.1-flash-lite"
    gemini_assistant_fallback_model: Literal["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"] | None = None
    groq_model: Literal["openai/gpt-oss-20b", "openai/gpt-oss-120b"] = "openai/gpt-oss-20b"
    gemini_quota: Quota = Field(default_factory=Quota)
    groq_quota: Quota = Field(default_factory=Quota)
    llm_timeout_seconds: float = Field(15, gt=0, le=60)
    llm_queue_timeout_seconds: float = Field(5, gt=0, le=30)
    llm_attempts: int = Field(2, ge=1, le=3)
    llm_backoff_seconds: float = Field(0.5, ge=0, le=5)
    llm_max_output_tokens: int = Field(1200, ge=128, le=2048)
    llm_fallback_enabled: bool = False
    explanation_groq_fallback_enabled: bool = True
    llm_cache_seconds: int = Field(900, ge=1, le=86_400)
    llm_cache_entries: int = Field(128, ge=1, le=1024)
    llm_ledger_path: Path = Path(__file__).resolve().parents[2] / ".cache" / "llm.sqlite3"
    pipeline_enabled: bool = False
    pipeline_interval_minutes: int = Field(15, ge=1, le=1440)
    pipeline_daily_articles: int = Field(3, ge=0, le=50)
    pipeline_groq_daily_requests: int = Field(4, ge=0, le=100)
    pipeline_gemini_daily_requests: int = Field(3, ge=0, le=100)
    pipeline_batch_size: int = Field(2, ge=1, le=3)
    pipeline_recent_days: int = Field(7, ge=1, le=30)
    pipeline_importance_threshold: int = Field(80, ge=0, le=100)
    pipeline_max_attempts: int = Field(3, ge=1, le=8)
    pipeline_job_timeout_seconds: int = Field(180, ge=30, le=600)
    tavily_api_key: SecretStr | None = None
    provider_keys_path: Path = Path(__file__).resolve().parents[2] / ".provider-keys.json"
    tavily_daily_requests: int = Field(8, ge=0, le=30)
    assistant_daily_turns_per_user: int = Field(8, ge=1, le=30)
    assistant_groq_daily_requests: int = Field(12, ge=0, le=60)
    assistant_gemini_daily_requests: int = Field(12, ge=0, le=60)
    nvd_api_key: SecretStr | None = None
    nvd_daily_requests: int = Field(18, ge=0, le=100)
    cisa_daily_requests: int = Field(4, ge=0, le=12)
    arxiv_daily_requests: int = Field(18, ge=0, le=100)
    news_sources: list[Source] = Field(default=DEFAULT_SOURCES, min_length=1, max_length=20)
    news_cache_seconds: int = Field(default=900, ge=60, le=86400)
    news_concurrency: int = Field(default=4, ge=1, le=8)
    news_timeout_seconds: float = Field(default=8, gt=0, le=30)
    news_refresh_interval_seconds: int = Field(default=60, ge=60, le=86400)

    @model_validator(mode="after")
    def validate_supabase(self):
        key = self.supabase_service_role_key
        configured = (bool(self.supabase_url), bool(key and key.get_secret_value()))
        if (any(configured) or self.app_env == "production") and not all(configured):
            raise ValueError("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY together")
        if all(configured):
            url = HttpUrl(self.supabase_url)
            if url.username or url.password or url.query or url.fragment or url.path not in {None, "/"}:
                raise ValueError("Use the Supabase project origin")
            if url.scheme != "https" and url.host not in {"localhost", "127.0.0.1", "[::1]"}:
                raise ValueError("Supabase must use HTTPS outside loopback")
        return self

    @field_validator("local_owner_id", mode="before")
    @classmethod
    def blank_owner(cls, value):
        return value or None

    @field_validator("cors_origins")
    @classmethod
    def local_origins_only(cls, values):
        for value in values:
            url = HttpUrl(value)
            if (url.host not in {"localhost", "127.0.0.1", "[::1]"} or url.username or url.password
                    or url.path not in {None, "/"} or value.endswith("/") or url.query or url.fragment):
                raise ValueError("CORS origins must be exact loopback frontend origins")
        return values

    @field_validator("news_sources")
    @classmethod
    def unique_sources(cls, sources: list[Source]) -> list[Source]:
        if len({source.id for source in sources}) != len(sources):
            raise ValueError("News source IDs must be unique")
        return sources

