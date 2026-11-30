import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.llm.router import LLMError
from app.pipeline.models import Citation, StoredExplanation

logger = logging.getLogger(__name__)


@dataclass
class Counts:
    summarized: int = 0
    analyzed: int = 0
    deferred: int = 0
    failed: int = 0


def citation(article):
    return Citation(source=article.source, url=article.original_url)


class AnalysisPipeline:
    def __init__(self, collector, router, store, settings):
        self.collector = collector
        self.router = router
        self.store = store
        self.settings = settings
        self.explanations_inflight = {}

    def provider_enabled(self, name):
        return (self.router.providers[name].provider is not None
                and getattr(self.settings, f"pipeline_{name}_daily_requests") > 0)

    async def tick(self):
        run_id = str(uuid4())
        timeout = self.settings.pipeline_job_timeout_seconds
        summarize = self.provider_enabled("groq") and self.settings.pipeline_daily_articles > 0
        if not await self.store.begin(run_id, timeout + 30, summarize):
            return

        counts = Counts()
        outcome = "completed"
        try:
            async with asyncio.timeout(timeout):
                await self.collector.collect(scheduled=True)
                if summarize:
                    await self.summarize(run_id, counts)
                if self.provider_enabled("gemini"):
                    await self.analyze(run_id, counts)
            if counts.failed:
                outcome = "failed"
            elif counts.deferred:
                outcome = "deferred"
        except asyncio.CancelledError:
            outcome = "interrupted"
            raise
        except Exception:
            outcome = "failed"
            logger.warning("Scheduled collection or analysis failed")
        finally:
            await self.store.finish(run_id, outcome, counts)

    async def mark_processing(self, run_id, stage, articles):
        claimed = []
        for article in articles:
            if await self.store.write(run_id, article, stage, "processing", {}, article.attempts):
                claimed.append(article)
        return claimed

    async def summarize(self, run_id, counts):
        articles = await self.store.candidates(run_id, "summary", self.settings.pipeline_batch_size, self.settings)
        articles = await self.mark_processing(run_id, "summary", articles)
        if not articles:
            return
        try:
            output = await self.router.run_pipeline("article_batch", articles)
        except LLMError as exc:
            await self.defer(run_id, counts, "summary", articles, exc)
            return
        for brief in output.articles:
            article = articles[brief.index - 1]
            result = brief.model_dump(exclude={"index", "category"}) | {
                "classification": brief.category, "citations": [citation(article).model_dump()],
            }
            if await self.store.write(run_id, article, "summary", "summarized", result, article.attempts + 1):
                counts.summarized += 1

    async def analyze(self, run_id, counts):
        articles = await self.store.candidates(run_id, "insight", 1, self.settings)
        for article in await self.mark_processing(run_id, "insight", articles):
            try:
                output = await self.router.run_pipeline("story_insight", [article])
            except LLMError as exc:
                await self.defer(run_id, counts, "insight", [article], exc)
                continue
            result = output.model_dump(exclude={"citations"}) | {
                "citations": [citation(article).model_dump()],
            }
            if await self.store.write(run_id, article, "insight", "analyzed", result, article.attempts + 1):
                counts.analyzed += 1

    async def defer(self, run_id, counts, stage, articles, error):
        for article in articles:
            capped = error.code == 429
            attempts = article.attempts + int(not capped)
            terminal = attempts >= self.settings.pipeline_max_attempts or error.code == 422
            if terminal:
                attempts = self.settings.pipeline_max_attempts
            wait = max(error.retry_after or 0, 60 * 2 ** min(attempts, 6))
            retry_at = None if terminal else datetime.now(UTC) + timedelta(seconds=wait)
            if await self.store.write(run_id, article, stage, "failed" if terminal else "retrying", {}, attempts, retry_at):
                if terminal:
                    counts.failed += 1
                else:
                    counts.deferred += 1

    async def explain(self, article_id, depth):
        article = await self.store.article(article_id)
        if article is None:
            raise LLMError(404, "Article not found")
        if cached := await self.store.explanation(article, depth):
            return cached

        key = (article.id, article.content_revision, depth)
        task = self.explanations_inflight.get(key)
        if task is None:
            task = asyncio.create_task(self._generate_explanation(article, depth, key))
            self.explanations_inflight[key] = task
            task.add_done_callback(lambda finished: None if finished.cancelled() else finished.exception())
        return await asyncio.shield(task)

    async def _generate_explanation(self, article, depth, key):
        try:
            # Another request can finish while the initial cache read is in flight.
            if cached := await self.store.explanation(article, depth):
                return cached
            output = await self.router.run_pipeline(f"{depth}_explanation", [article])
            result = StoredExplanation(explanation=output.explanation, citations=[citation(article)], updated_at=datetime.now(UTC))
            if not await self.store.save_explanation(article, depth, result):
                raise LLMError(409, "Article changed while the explanation was generated. Retry with the latest revision.")
            return result
        finally:
            self.explanations_inflight.pop(key, None)

