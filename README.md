# News Intelligence Platform

A dashboard for AI technology and AI security news. Public workspaces cover collected stories, vulnerability records and research papers. One local owner has saved stories, contextual chat, followed topics, in-app alerts, daily briefings, and direct access to Admin.

## Prerequisites

Use Python 3.11+ and Node.js 22.12+ with npm. On Windows PowerShell, substitute `npm.cmd` for `npm` if script execution is disabled.

## Supabase setup

1. Keep your existing Supabase Free project and its Data API enabled. In SQL Editor, apply any missing files in [supabase/migrations](supabase/migrations) in filename order. An up-to-date project only needs [007 local owner](supabase/migrations/202611290007_local_owner.sql). It adds a service-role-only function and does not modify existing rows.
2. Keep your existing `backend/.env`, or copy [backend/.env.example](backend/.env.example). Set `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and `LOCAL_OWNER_ID`. Use the UUID of the existing Supabase user whose data you want to keep using. Find it in the Supabase dashboard under **Authentication ? Users**. The UUID is a persistent database identity. The browser never signs in. If this is a new database, create a single identity in the dashboard and copy its UUID. Retain that row because private records reference it.
3. Keep Supabase keys and provider keys in `backend/.env`. The frontend requires no Supabase URL, publishable key, or credentials. Its optional [environment example](frontend/.env.example) only changes the loopback API proxy target.

### Run locally

Use Python 3.11+ and Node.js 22.12+. In PowerShell, from the repository root:

```powershell
cd backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv/Scripts/python.exe -m app
```

On macOS and Linux, use `.venv/bin/python`. The entry point binds FastAPI to `127.0.0.1:8000` and disables forwarded-header trust. For development reload, run `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --reload` with the virtual environment interpreter.

In a second terminal, from the repository root:

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

On macOS and Linux, use `npm`. Open `http://127.0.0.1:5173`. Vite binds to loopback and proxies `/api` to FastAPI. The frontend and Admin open directly. The API rejects non-loopback peers and hosts and browser origins outside the configured loopback frontend list. Private and administrative routes also expect the dashboard's `X-Local-Client: 1` header, which prevents ordinary cross-site form submissions and is not an authentication credential. Include that header when calling those routes with curl or FastAPI's local docs. Keep this application on a trusted local machine, since anyone with access to that machine can use it as the owner.

Without the Supabase configuration, public RSS browsing and provider metrics remain available, and owner features report a setup error.

## News collection

The default registry uses the public feeds from [OpenAI](https://openai.com/news/rss.xml), [Google DeepMind](https://deepmind.google/blog/rss.xml), [Hugging Face](https://huggingface.co/blog/feed.xml), [Microsoft Security](https://www.microsoft.com/en-us/security/blog/feed/), [The Hacker News](https://feeds.feedburner.com/TheHackersNews), and [BleepingComputer](https://www.bleepingcomputer.com/feed/). A reachable feed can return zero relevant stories. The filter looks for AI terms and requires a security signal for AI Security coverage. Security-relevant articles from technology sources also appear under AI Security.

Set `NEWS_SOURCES` in `backend/.env` to replace the defaults with a JSON array of trusted, operator-maintained records. Each record has `id`, `name`, `feed_url`, `website_url`, and `category` (`ai-technology` or `ai-security`). List the preferred publisher first when duplicate stories appear in multiple feeds. Use the final feed URL because redirects are rejected. Feed URLs come from server configuration.

The defaults allow four simultaneous requests, an eight-second deadline per feed, and 15 minutes between on-demand collections. In Supabase mode, PostgreSQL retains articles through restarts and feed outages, enforces database uniqueness, and searches indexed article titles, descriptions, and source names by word. Each collection stores source status, timestamps, and RSS usage. News pages are cached in process for up to 30 seconds and invalidated on writes by that process. Use one backend worker to coalesce feed requests and enforce the manual refresh cooldown without concurrent attempts across workers. See `.env.example` for the settings.

| Endpoint | Behavior |
| --- | --- |
| `GET /api/news` | Accepts `category`, `source` (source ID), `q`, inclusive UTC publication dates `from_date` and `to_date`, `importance` (minimum score), `sort=newest\|oldest\|relevance\|importance`, `page`, and `page_size` (up to 50). Unknown publication dates appear last in date sorting and are excluded from date filters. Articles without an AI score are excluded when an importance filter is applied. |
| `GET /api/news/sources` | Shows configured URLs and the last collection status per source. Before the first collection, sources show `pending`. |
| `GET /api/news/{id}` | Returns a stored article with any current published analysis, or HTTP 404 for an unknown ID. |
| `POST /api/news/refresh` | Uses the local dashboard request marker `X-Local-Client: 1`. The default cooldown is 60 seconds. HTTP 429 includes `Retry-After`. |

Home's briefing highlights a recent story, ranks the top stories in each category using saved importance scores where available, and counts stories published on the current UTC day. Trending counts come from recurring terms and stored tags in up to 50 recent stories. Recently saved stories come from the configured owner's bookmarks. The global search opens a shareable URL that keeps filters and sorting in its query parameters.

Open a story title to view its detail page, saved AI analysis and citations, related stories, bookmark action, and shareable link. Opening the detail view uses no LLM quota. Any reader can switch between saved technical or plain-language explanations. The local owner can request a missing version, and the backend reuses stored versions for the current article revision.

## Optional Gemini and Groq integration

You can add or replace provider keys under **Admin → Provider API keys**. Saved keys apply to new requests immediately. They are written to the ignored, backend-only `backend/.provider-keys.json` file and take precedence over the corresponding `.env` keys on startup. The Admin page displays whether a key is configured. If you edit only `.env`, restart FastAPI. The assistant can answer when saved history is temporarily unavailable, but those turns might not persist.

1. Keep the Gemini Developer API project on Free with Cloud Billing unlinked, and keep the GroqCloud organization on the Free Plan. Use dedicated free-tier keys and check the model and limits in each provider console. The app uses standard text requests and has no billing, batch, grounding, or paid-tier integration. [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite) · [Groq Free Plan limits](https://console.groq.com/docs/rate-limits) · [Groq billing](https://console.groq.com/docs/billing-faqs)
2. Install the updated backend requirements. Set `GEMINI_API_KEY` and/or `GROQ_API_KEY` in `backend/.env` and restart FastAPI. A blank key disables that provider. Public news and account features work without either LLM key. Direct analysis and on-demand explanations use the local API. The assistant uses the fixed owner and its own limits.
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

1. Apply the migrations and install the updated backend requirements. Configure Supabase and optional free-tier LLM credentials as above. Set `PIPELINE_ENABLED=true` in `backend/.env`, then restart FastAPI. The scheduler starts immediately and defaults to a 15-minute interval. It reuses a collection from the previous 30 seconds.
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
| Supabase | `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SERVICE_ROLE_KEY` | Persistent storage and local owner features |
| Groq | `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_QUOTA` | AI article processing and query refinement |
| Gemini | `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_QUOTA` | AI synthesis, research analysis and new explanations |
| Tavily | `TAVILY_API_KEY`, `TAVILY_DAILY_REQUESTS` | Optional on-demand web search |
| Public trackers | Optional `NVD_API_KEY`, `NVD_DAILY_REQUESTS`, `CISA_DAILY_REQUESTS`, `ARXIV_DAILY_REQUESTS` | Keyless public sources with bounded daily calls. CISA and arXiv require no key. |

The frontend uses same-origin `/api`. All Supabase and provider credentials stay on the backend. Configure assistant attempt caps with `ASSISTANT_GROQ_DAILY_REQUESTS`, `ASSISTANT_GEMINI_DAILY_REQUESTS`, and `ASSISTANT_DAILY_TURNS_PER_USER`. These caps are separate from scheduled analysis caps and also honor each model provider’s global quota. A zero external-source or assistant-provider cap disables calls for that budget. Keep the ledger path writable and persistent for full provider operation. Queue sizes, timeouts, retries, fallback, and cache behavior are described in `.env.example`.

## Local architecture

The React/Vite browser client calls only the loopback FastAPI proxy for data operations. FastAPI uses the server-configured UUID for private records and uses its service role to call Supabase. The SQL migration exposes a limited service-role-only wrapper for owner-scoped operations and retains existing anonymous restrictions and RLS policies. APScheduler runs the leased collector and analysis pipeline. LangGraph controls stored retrieval and optional Tavily lookup, and the LLM router applies provider and workload limits. SQLite persists quota counters locally. Browser speech works independently of the AI providers.

See [DEPLOYMENT.md](DEPLOYMENT.md) for the local production-build profile.

## Checks

- From `frontend/`, run `npm run build` for TypeScript and the production bundle. Run `npm run preview` to serve the built bundle locally.
- From `backend/`, run `python -m pytest` using the virtual environment interpreter. The suite covers health, CORS, news collection and storage, and mocked LLM SDK requests, routing, output validation, quotas, caching, and admin authorization. If Windows blocks pytest's temp directory in a sandbox, set `--basetemp` to a fresh path under `.pytest_cache`.
- Against a disposable Supabase database with all migrations applied, run `psql -v ON_ERROR_STOP=1 -f supabase/tests/storage.sql -f supabase/tests/pipeline.sql -f supabase/tests/discovery.sql -f supabase/tests/accounts_intelligence.sql -f supabase/tests/local_owner.sql` using the database connection for that environment. The tests roll back their fixtures.
- From `frontend/`, install the test browser with `npx playwright install chromium`, then run `npm run test:e2e`. Set `BROWSER_EXECUTABLE` to use an installed Chromium or Edge executable. The suite builds with fixture-only public settings, starts a local preview, and mocks FastAPI and speech calls. Rebuild after the test before publishing production assets.
- To verify the configured local workspace, open Admin, Library, Settings, AI Assistant, Alerts, and Daily Briefing directly. Confirm bookmarks persist across refresh and restarts, and use the SQL suite to verify cross-owner isolation.

## Structure

- `frontend/src/components/` contains the dashboard shell, live status, and shadcn-style UI primitives.
- `frontend/src/pages/` contains the news, account, Library, Settings, and Admin pages.
- `frontend/src/lib/` contains navigation, API access, the owner API, and theme state.
- `backend/app/api/` contains the health and news routes. `backend/app/core/` contains settings and authorization. `backend/app/news/` contains RSS collection, normalization, and the PostgreSQL storage adapter.
- `backend/app/llm/` contains the LLM router, provider adapters, validation, and usage ledger.
- `backend/app/pipeline/` contains scheduled analysis, retries, application status, and persisted explanations.
- `backend/app/assistant.py` contains the LangGraph workflow. `backend/app/intelligence.py` handles public source adapters and bounded caches.
- `supabase/` contains SQL migrations and database tests.
- [AGENTS.md](AGENTS.md) records the provider routing, free-tier limits, and untrusted-content handling planned for later work.

