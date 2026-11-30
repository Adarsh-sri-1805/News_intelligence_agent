from app.pipeline.models import Candidate, JobRun, StoredExplanation


class PipelineStore:
    def __init__(self, news_store):
        self.news_store = news_store

    async def rpc(self, name, **payload):
        response = await self.news_store.request("POST", f"rpc/{name}", json=payload)
        return response.json() if response.content else None

    async def begin(self, run_id, lease_seconds, activate):
        return await self.rpc("begin_analysis_run", run_id=run_id, lease_seconds=lease_seconds, activate=activate)

    async def finish(self, run_id, outcome, counts):
        await self.rpc("finish_analysis_run", run_id=run_id, outcome=outcome,
                       summary_count=counts.summarized, insight_count=counts.analyzed,
                       deferred_count=counts.deferred, failed_count=counts.failed)

    async def candidates(self, run_id, stage, limit, settings):
        rows = await self.rpc(
            "analysis_candidates", run_id=run_id, stage=stage, batch_size=limit,
            daily_articles=settings.pipeline_daily_articles, recent_days=settings.pipeline_recent_days,
            importance_threshold=settings.pipeline_importance_threshold, max_attempts=settings.pipeline_max_attempts,
        )
        return [Candidate.model_validate(row) for row in rows]

    async def write(self, run_id, article, stage, status, result, attempts, retry_at=None):
        saved = await self.rpc(
            "write_article_analysis", run_id=run_id, requested_id=article.id,
            revision=article.content_revision.isoformat(), stage=stage, state=status,
            result=result, attempts=attempts, retry_at=retry_at.isoformat() if retry_at else None,
        )
        return saved

    async def runs(self):
        response = await self.news_store.request("GET", "analysis_job_runs", params={
            "order": "started_at.desc", "limit": 20,
        })
        return [JobRun.model_validate(row) for row in response.json()]

    async def article(self, article_id):
        response = await self.news_store.request("GET", "articles", params={"id": f"eq.{article_id}", "limit": 1})
        rows = response.json()
        return Candidate.model_validate(rows[0]) if rows else None

    async def explanation(self, article, depth):
        response = await self.news_store.request("GET", "current_article_analysis", params={
            "select": "metadata", "article_id": f"eq.{article.id}", "article_revision": f"eq.{article.content_revision.isoformat()}",
        })
        rows = response.json()
        if rows and (saved := rows[0]["metadata"].get(depth)):
            return StoredExplanation.model_validate(saved)
        return None

    async def save_explanation(self, article, depth, result):
        return await self.rpc(
            "save_article_explanation", requested_id=article.id, revision=article.content_revision.isoformat(),
            depth=depth, result=result.model_dump(mode="json"),
        )

