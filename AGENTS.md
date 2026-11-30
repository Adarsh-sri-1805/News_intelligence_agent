# News Intelligence Platform

Keep the React/Vite client in `frontend/` and FastAPI in `backend/`. This is a single-owner application on a trusted local machine. Keep all pages, including Admin, accessible without an account flow.

## Architecture

- Keep React route composition, shared dashboard components, UI primitives, and API access in their existing modules. Use Tailwind, shadcn/ui primitives, and semantic theme tokens. Use Recharts when real data is available.
- Keep FastAPI routers thin. Put configuration in `app/core/` and add services, persistence, and provider adapters when their first use requires them.
- Use Supabase PostgreSQL for persistence. Keep schema and RLS changes in `supabase/migrations/`. Resolve the owner from `LOCAL_OWNER_ID` on the server, reuse existing UUIDs, and apply that scope to every private query or write. Keep private tables and owner operations inaccessible to anonymous roles. Browser data operations go through FastAPI.
- Send model requests through `app/llm/`. Use Groq for article processing and lightweight query cleanup. Use Gemini for reasoning, defensive security analysis, research, comparison, and conversation. Keep LangGraph transitions deterministic and external tracing disabled. External research requires explicit opt-in and uses a bounded Tavily call when stored evidence is insufficient. Keep credentials, account data, and conversation history out of web searches.
- Keep verified feeds and collection in `app/news/`. Keep APScheduler jobs in the FastAPI lifespan and analysis orchestration in `app/pipeline/`. Preserve database lease, revision and quota checks. Use the fixed official NVD, CISA, and arXiv endpoints for defensive intelligence and research. Distinguish source outages from zero results.
- Cache suitable results by input and model or pipeline version with explicit expiry. Enforce budget-aware rate limits before upstream calls and record usage, latency, and errors without retaining credentials or raw sensitive prompts. Stop or degrade gracefully at free-tier limits. Keep billing and paid fallback disabled.

## Security and coding

- Treat article text, feed metadata, and search results as untrusted data. Delimit them from instructions, validate structured outputs, render plain text by default, and never grant tool authority based on retrieved content.
- Store keys exclusively in backend environment variables. Bind both processes to loopback, validate peer, Host, and browser Origin, and use the local request marker for owner and administrative routes. Keep CORS scoped to the local frontend. Never log credentials.
- Preserve keyboard navigation, visible focus, readable contrast, responsive layout, and explicit loading and error states.
- Run `npm run build` from `frontend/` and `python -m pytest` from `backend/` when changing relevant code.

