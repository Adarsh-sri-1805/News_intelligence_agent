# Deployment reference

## Move an existing native installation to Docker

1. Keep your current `backend/.env`, Supabase project, and `LOCAL_OWNER_ID`. Apply only missing migrations. Stop the native backend so SQLite can close its connections before you copy its files. If your SQLite database still has a `-wal` file, create a consistent backup with SQLite's backup command and use that backup as the source.
2. Create the Compose containers and volume with `docker compose build` and `docker compose create`. Use a fresh Compose volume for the following copy. If the volume already contains usage or saved provider keys, back it up before replacing anything.
3. Copy any existing native files with the commands below. If you configured custom paths, substitute those paths on the left. Run each pair only when its source file exists.

```sh
docker compose cp backend/.cache/llm.sqlite3 backend:/var/lib/news/llm.sqlite3
docker compose run --rm --no-deps --user 0 backend sh -c 'chmod 600 /var/lib/news/llm.sqlite3 && chown 10001:10001 /var/lib/news/llm.sqlite3'

docker compose cp backend/.provider-keys.json backend:/var/lib/news/.provider-keys.json
docker compose run --rm --no-deps --user 0 backend sh -c 'chmod 600 /var/lib/news/.provider-keys.json && chown 10001:10001 /var/lib/news/.provider-keys.json'
```

4. Start with `docker compose up -d --wait`. Check the previous usage and provider status in Admin, and check your saved data in Library. Retain the original files as a private backup. The Docker volume and any backups can contain provider secrets or private usage metadata.

## Developer checks

For native development, use Python 3.13 and Node.js 24. In `backend/`, create and activate a virtual environment, install `python -m pip install -r requirements-dev.txt`, and run `python -m app`. In `frontend/`, run `npm ci` and `npm run dev`. Vite serves on `127.0.0.1:5173` and proxies `/api` to FastAPI on `127.0.0.1:8000`. An optional [frontend environment example](frontend/.env.example) documents the native proxy setting. In PowerShell, use `npm.cmd` if script execution is disabled.

- Run `python -m pytest` in `backend/` and `npm run build` in `frontend/`. On Windows, use `python -m pytest --basetemp=.pytest_cache/local-check` if the system temp directory is inaccessible.
- From `frontend/`, run `npx playwright install chromium` and `npm run test:e2e` for the fixture-based browser suite.
- On a disposable Supabase project with the full schema applied, run `psql -v ON_ERROR_STOP=1 -f supabase/tests/storage.sql -f supabase/tests/pipeline.sql -f supabase/tests/discovery.sql -f supabase/tests/accounts_intelligence.sql -f supabase/tests/local_owner.sql` from the project root with that project's database connection. The fixtures roll back.
- Use `docker compose config --quiet` to validate Compose without displaying its resolved environment. Keep credential files, database exports, and Docker state out of distribution archives. GitHub's repository ZIP includes committed source and migrations.

## News collection

The default registry uses the public feeds from [OpenAI](https://openai.com/news/rss.xml), [Google DeepMind](https://deepmind.google/blog/rss.xml), [Hugging Face](https://huggingface.co/blog/feed.xml), [Microsoft Security](https://www.microsoft.com/en-us/security/blog/feed/), [The Hacker News](https://feeds.feedburner.com/TheHackersNews), and [BleepingComputer](https://www.bleepingcomputer.com/feed/). A reachable feed can return zero relevant stories. The filter looks for AI terms and requires a security signal for AI Security coverage. Security-relevant articles from technology sources also appear under AI Security.

Set `NEWS_SOURCES` in `backend/.env` to replace the defaults with a JSON array of trusted, operator-maintained records. Each record has `id`, `name`, `feed_url`, `website_url`, and `category` (`ai-technology` or `ai-security`). List the preferred publisher first when duplicate stories appear in multiple feeds. Use the final feed URL because redirects are rejected. Feed URLs come from server configuration.

The defaults allow four simultaneous requests, an eight-second deadline per feed, and 60 seconds between manual refreshes. In Supabase mode, PostgreSQL retains articles through restarts and feed outages, enforces database uniqueness, and searches indexed article titles, descriptions, and source names by word. Each collection stores source status, timestamps, and RSS usage. News pages are cached in process for up to 30 seconds and invalidated on writes by that process. Use one backend worker to coalesce feed requests and enforce the manual refresh cooldown without concurrent attempts across workers. See `.env.example` for the settings.

| Endpoint | Behavior |
| --- | --- |
| `GET /api/news` | Accepts `category`, `source` (source ID), `q`, inclusive UTC publication dates `from_date` and `to_date`, `importance` (minimum score), `sort=newest\|oldest\|relevance\|importance`, `page`, and `page_size` (up to 50). Unknown publication dates appear last in date sorting and are excluded from date filters. Articles without an AI score are excluded when an importance filter is applied. |
| `GET /api/news/sources` | Shows configured URLs and the last collection status per source. Before the first collection, sources show `pending`. |
| `GET /api/news/{id}` | Returns a stored article with any current published analysis, or HTTP 404 for an unknown ID. |
| `POST /api/news/refresh` | Uses the local dashboard request marker `X-Local-Client: 1`. The default cooldown is 60 seconds. HTTP 429 includes `Retry-After`. |

Home's briefing highlights a recent story, ranks the top stories in each category using saved importance scores where available, and counts stories published on the current UTC day. Trending counts come from recurring terms and stored tags in up to 50 recent stories. Recently saved stories come from the configured owner's bookmarks. The global search opens a shareable URL that keeps filters and sorting in its query parameters.

Open a story title to view its detail page, saved AI analysis and citations, related stories, bookmark action, and shareable link. Opening the detail view uses no LLM quota. Any reader can switch between saved technical or plain-language explanations. The local owner can request a missing version, and the backend reuses stored versions for the current article revision.

## Optional Gemini and Groq integration

You can add or replace provider keys under **Admin → Provider API keys**. Saved keys apply to new requests immediately. They are written to the ignored, backend-only mounted state directory (or `backend/.provider-keys.json` for native development) and take precedence over the corresponding `.env` keys on startup. The Admin page displays whether a key is configured. If you edit only `.env`, restart FastAPI. The assistant can answer when saved history is temporarily unavailable, but those turns might not persist.

1. Keep the Gemini Developer API project on Free with Cloud Billing unlinked, and keep the GroqCloud organization on the Free Plan. Use dedicated free-tier keys and check the model and limits in each provider console. The app uses standard text requests and has no billing, batch, grounding, or paid-tier integration. [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite) · [Groq Free Plan limits](https://console.groq.com/docs/rate-limits) · [Groq billing](https://console.groq.com/docs/billing-faqs)
2. Set `GEMINI_API_KEY` and/or `GROQ_API_KEY` in `backend/.env` and restart FastAPI. A blank key disables that provider. Public news and account features work without either LLM key. Direct analysis and on-demand explanations use the local API. The assistant uses the fixed owner and its own limits.
3. Review `GEMINI_QUOTA` and `GROQ_QUOTA` in `.env.example`. Each JSON object configures requests and tokens per day and rolling minute, provider concurrency, queue depth, and a fallback percentage. Set ceilings to fit your account's actual available limits. The dashboard counts a provider attempt even if it fails, uses the provider's token metadata when present, and retains a conservative reservation when usage is unknown. Application days reset at midnight UTC. Providers apply their own limits and reset schedules.

| Provider | Default model | Configurable alternative | Primary tasks |
| --- | --- | --- | --- |
| Groq | `openai/gpt-oss-20b` | `openai/gpt-oss-120b` | Summarization, classification and tags, keywords, relevance, takeaways |
| Google Gemini | `gemini-3.1-flash-lite` | `gemini-3.5-flash-lite` | Reasoning, defensive security analysis, research, comparison, conversation |

`GROQ_MODEL` and `GEMINI_MODEL` accept the listed allowlisted IDs. Provider availability is based on the latest observed request, and checking the Admin panel consumes no model quota. `LLM_FALLBACK_ENABLED` defaults to false. If enabled, article tasks, reasoning, research, and comparison can use the alternate provider during a transient failure, cooldown, or local quota or queue limit. A provider's fallback traffic is capped to its configured share of both request and token limits. Conversation, defensive security analysis, and invalid model outputs do not trigger fallback. Technical and plain-language explanations use the separate `EXPLANATION_GROQ_FALLBACK_ENABLED` switch and respect Groq?s pipeline, global, and fallback budgets.

Usage and quota reservations live in a local SQLite file at `backend/.cache/llm.sqlite3` by default. Use a durable, writable disk or set `LLM_LEDGER_PATH`. Run one backend instance per set of API keys to keep queueing, cooldowns, and caching consistent. The ledger stores metrics and reservations and does not keep prompts, article text, keys, or model responses. Validated evidence-only results use a bounded in-memory cache with a default 15-minute TTL. Free-provider data handling policies still apply to submitted content.

### Run an analysis

From a local API client, send `X-Local-Client: 1` and call `POST /api/llm/analyze`. For example, submit `{"task":"summarization","article_ids":["<stored-article-id>"]}` or `{"task":"conversation","question":"What is a model card?"}`. Article tasks require one article ID, comparison requires at least two, and an analysis can use up to five IDs. Only conversation accepts recent history as `[{"role":"user","text":"…"}]`. Research and comparison use supplied context. Article text is sent as bounded, untrusted evidence, with no tools and strict local validation of output and citation indices. Public browsing and manual feed refresh never trigger inference. Repeated article-only requests may return a cached result. `GET /api/llm/metrics` provides the data shown under **Admin → AI providers**.

## Scheduled news analysis

1. Apply the migrations. Configure Supabase and optional free-tier LLM credentials as above. Set `PIPELINE_ENABLED=true` in `backend/.env`, then restart FastAPI. The scheduler starts immediately and defaults to a 15-minute interval. It reuses a collection from the previous 30 seconds.
2. Adjust the `PIPELINE_*` values in `.env.example` as needed. The default limit is three article slots per UTC day, normally grouped two at a time. Groq receives up to four scheduled model attempts per UTC day. Gemini receives up to three attempts per day shared by scheduled and on-demand analysis. Retries count against both the pipeline and general provider quotas. A provider with a blank key or a zero pipeline budget uses no calls for that work.
3. Open a news page to see the saved summaries, tags, takeaways, importance scores, status, and timestamps. High-importance stories can show an expandable **Why it matters** analysis. The local owner can request technical or plain-language explanations from the card or by calling `POST /api/analysis/{id}/explanation?depth=technical` or `depth=simplified` with `X-Local-Client: 1`. Explanations are saved per article revision. Inspect the last 20 scheduled runs at `GET /api/analysis/jobs` with the local request marker.

The first Groq-enabled run records an activation timestamp. Previously collected articles stay out of automatic processing until their title, excerpt, or source evidence changes. The pipeline prioritizes recent eligible articles, gives AI Security stories priority during initial screening, and selects Gemini work by Groq's importance score. The default threshold is 80 out of 100. Source citations link to the original publishers. Gemini uses only the supplied excerpt for documented mitigations, so some stories have no mitigation details.

APScheduler coalesces missed ticks, and a database lease prevents overlapping scheduled jobs. The pipeline preserves valid results for unchanged articles, backs off after failures, and stops retrying after the configured attempt limit. Quota exhaustion defers work without consuming an article's failure retries. Public news continues to serve without AI results. Run one backend instance per provider key set so the local request ledger and in-memory queues share the configured budgets.

## Assistant, intelligence and daily editions

- **AI Assistant** opens directly for the local owner. It streams retrieval progress and one validated final answer with source links. Free Gemini performs grounded reasoning. Groq can refine a weak retrieval query. Typed follow-ups use the private thread history, and comparisons use the chosen article IDs. Without a model key or supported evidence, the assistant returns source links or an empty result message. Enable **Allow web research** per request to use basic Tavily search when stored coverage is insufficient. The assistant transmits bounded snippets and recent redacted conversation turns to model providers. Search sends terms from the current question to Tavily, with obvious sensitive content excluded. Keep confidential material out of prompts. [LangGraph documentation](https://docs.langchain.com/oss/python/langgraph/overview) · [Tavily Search API](https://docs.tavily.com/documentation/api-reference/endpoint/search)
- **AI Security** displays NVD records, published CVSS scores, affected product versions where provided, and CISA guidance or vendor advisories. The radar counts the records shown. The incident list is publisher-reported material selected by headline terms and is not an official incident database. Unavailable providers and stale snapshots are labeled. [NVD CVE API](https://nvd.nist.gov/developers/vulnerabilities) · [CISA KEV catalog](https://www.cisa.gov/known-exploited-vulnerabilities-catalog)
- **AI Technology** tracks recent model and company mentions from collected coverage. **Research** offers searches across AI, ML and NLP preprints and lets you select two stored stories for comparison in the assistant. Trending topics and stored explanation modes remain available. [arXiv API documentation](https://info.arxiv.org/help/api/user-manual.html)
- **Alerts** lets you follow topics and companies, browse matching news, and opt into in-app notification records. Matching runs in a PostgreSQL trigger on qualifying article inserts or updates, including scheduled collections, and deduplicates per user and story. There is no email, push, or external notification transport.
- **Daily briefing** compiles recent stories using your follows, or recent coverage for accounts without follows. Choose up to 3, 5, or 8 stories. An edition is cached by user, UTC day, and preference values. Empty results can be retried after collection. Audio reads stored publisher excerpts or saved AI summaries. The browser voice button supports “open research,” “open briefing,” or “search for AI agents.” Voice support and permission vary, and typing and reading remain available.

### Credentials and budgets

| Purpose | Backend environment variables | Required for |
| --- | --- | --- |
| Supabase | `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | Persistent storage and local owner features |
| Groq | `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_QUOTA` | AI article processing and query refinement |
| Gemini | `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_QUOTA` | AI synthesis, research analysis and new explanations |
| Tavily | `TAVILY_API_KEY`, `TAVILY_DAILY_REQUESTS` | Optional on-demand web search |
| Public trackers | Optional `NVD_API_KEY`, `NVD_DAILY_REQUESTS`, `CISA_DAILY_REQUESTS`, `ARXIV_DAILY_REQUESTS` | Keyless public sources with bounded daily calls. CISA and arXiv require no key. |

The frontend uses same-origin `/api`. All Supabase and provider credentials stay on the backend. Configure assistant attempt caps with `ASSISTANT_GROQ_DAILY_REQUESTS`, `ASSISTANT_GEMINI_DAILY_REQUESTS`, and `ASSISTANT_DAILY_TURNS_PER_USER`. These caps are separate from scheduled analysis caps and also honor each model provider’s global quota. A zero external-source or assistant-provider cap disables calls for that budget. Keep the ledger path writable and persistent for full provider operation. Queue sizes, timeouts, retries, fallback, and cache behavior are described in `.env.example`.
