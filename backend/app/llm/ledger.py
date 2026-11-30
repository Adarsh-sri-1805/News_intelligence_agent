import asyncio
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from time import time

from app.llm.config import Quota

DAY = 86_400


class QuotaExceeded(Exception):
    def __init__(self, *, daily: bool, retry_after: int):
        self.daily = daily
        self.retry_after = retry_after


class Ledger:
    """Persist reservations and aggregate metrics without storing prompts or outputs."""

    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.row_factory = sqlite3.Row
            db.executescript("""
                pragma foreign_keys = on;
                create table if not exists llm_requests (
                    id integer primary key,
                    provider text not null,
                    started real not null,
                    fallback integer not null,
                    charged integer not null,
                    input_tokens integer not null default 0,
                    output_tokens integer not null default 0,
                    total_tokens integer not null default 0,
                    latency_ms real,
                    ok integer
                );
                create index if not exists llm_requests_provider_time on llm_requests(provider, started);
                create index if not exists llm_requests_started on llm_requests(started);
                create table if not exists llm_pipeline_attempts (
                    request_id integer primary key references llm_requests(id) on delete cascade
                );
                create table if not exists llm_assistant_attempts (
                    request_id integer primary key references llm_requests(id) on delete cascade
                );
                create table if not exists llm_provider_errors (
                    request_id integer primary key references llm_requests(id) on delete cascade,
                    task text not null,
                    reason text not null
                );
                create table if not exists llm_cache_stats (
                    provider text not null, day integer not null,
                    hits integer not null, misses integer not null,
                    primary key(provider, day)
                );
            """)
            yield db

    async def reserve(self, provider, budget: Quota, charge: int, fallback: bool, pipeline_limit: int | None = None,
                      assistant_limit: int | None = None):
        return await asyncio.to_thread(self._reserve, provider, budget, charge, fallback, pipeline_limit, assistant_limit)

    def _reserve(self, provider, budget, charge, fallback, pipeline_limit, assistant_limit):
        with self.connect() as db:
            db.execute("begin immediate")
            now = time()
            day = int(now // DAY) * DAY
            day_usage = self._usage(db, provider, day)
            minute_usage = self._usage(db, provider, now - 60)
            workload = "llm_pipeline_attempts" if pipeline_limit is not None else "llm_assistant_attempts"
            limit = pipeline_limit if pipeline_limit is not None else assistant_limit
            if limit is not None:
                used = db.execute(f"""
                    select count(*) from llm_requests r join {workload} p on p.request_id = r.id
                    where r.provider = ? and r.started >= ?
                """, (provider, day)).fetchone()[0]
                if used >= limit:
                    raise QuotaExceeded(daily=True, retry_after=day + DAY - int(now))

            share = budget.fallback_percent
            for daily, usage, requests, tokens, retry_after in (
                (True, day_usage, budget.requests_per_day, budget.tokens_per_day, day + DAY - int(now)),
                (False, minute_usage, budget.requests_per_minute, budget.tokens_per_minute, 60),
            ):
                if usage["requests"] >= requests or usage["charged"] + charge > tokens or (
                    fallback and (
                        usage["fallback_count"] >= requests * share // 100
                        or usage["fallback_tokens"] + charge > tokens * share // 100
                    )
                ):
                    raise QuotaExceeded(daily=daily, retry_after=retry_after)
            db.execute("delete from llm_requests where started < ?", (day - 7 * DAY,))
            request_id = db.execute(
                "insert into llm_requests(provider, started, fallback, charged) values (?, ?, ?, ?)",
                (provider, now, int(fallback), charge),
            ).lastrowid
            if limit is not None:
                db.execute(f"insert into {workload} values (?)", (request_id,))
            return request_id

    @staticmethod
    def _usage(db, provider, since):
        return db.execute("""
            select count(*) as requests, coalesce(sum(charged), 0) as charged,
                coalesce(sum(fallback), 0) as fallback_count,
                coalesce(sum(case when fallback = 1 then charged else 0 end), 0) as fallback_tokens,
                coalesce(sum(input_tokens), 0) as input_tokens,
                coalesce(sum(output_tokens), 0) as output_tokens,
                coalesce(sum(total_tokens), 0) as total_tokens,
                coalesce(sum(case when ok = 0 then 1 else 0 end), 0) as failures,
                avg(latency_ms) as average_latency
            from llm_requests where provider = ? and started >= ?
        """, (provider, since)).fetchone()

    async def finish(self, request_id, ok, latency, usage, task, error):
        await asyncio.to_thread(self._finish, request_id, ok, latency, usage, task, error)

    def _finish(self, request_id, ok, latency, usage, task, error):
        with self.connect() as db:
            input_tokens, output_tokens, total = usage or (0, 0, 0)
            db.execute("""
                update llm_requests set ok = ?, latency_ms = ?, input_tokens = ?, output_tokens = ?,
                    total_tokens = ?, charged = coalesce(?, charged) where id = ?
            """, (int(ok), latency, input_tokens, output_tokens, total, total or None, request_id))

            if error:
                db.execute("insert into llm_provider_errors values (?, ?, ?)", (request_id, task, error))

    async def count_cache(self, provider, hit):
        await asyncio.to_thread(self._count_cache, provider, hit)

    def _count_cache(self, provider, hit):
        day = int(time() // DAY) * DAY
        with self.connect() as db:
            db.execute("delete from llm_cache_stats where day < ?", (day - 7 * DAY,))
            db.execute("""
                insert into llm_cache_stats(provider, day, hits, misses) values (?, ?, ?, ?)
                on conflict(provider, day) do update set hits = hits + excluded.hits, misses = misses + excluded.misses
            """, (provider, day, int(hit), int(not hit)))

    async def metrics(self, provider):
        return await asyncio.to_thread(self._metrics, provider)

    def _metrics(self, provider):
        now = time()
        day = int(now // DAY) * DAY
        with self.connect() as db:
            daily = dict(self._usage(db, provider, day))
            daily["pipeline_requests"] = db.execute("""
                select count(*) from llm_requests r join llm_pipeline_attempts p on p.request_id = r.id
                where r.provider = ? and r.started >= ?
            """, (provider, day)).fetchone()[0]
            minute = dict(self._usage(db, provider, now - 60))
            cache = db.execute(
                "select hits, misses from llm_cache_stats where provider = ? and day = ?", (provider, day)
            ).fetchone()
            latest = db.execute(
                "select ok from llm_requests where provider = ? and ok is not null order by started desc limit 1",
                (provider,),
            ).fetchone()
            error = db.execute("""
                select e.task, e.reason, strftime('%Y-%m-%dT%H:%M:%SZ', r.started, 'unixepoch') as occurred_at
                from llm_provider_errors e join llm_requests r on r.id = e.request_id
                where r.provider = ? order by r.started desc limit 1
            """, (provider,)).fetchone()
        return (daily, minute, tuple(cache) if cache else (0, 0),
                bool(latest["ok"]) if latest else None, dict(error) if error else None)

