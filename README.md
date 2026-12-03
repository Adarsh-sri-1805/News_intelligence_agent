# AI News Intelligence Platform

A private, single-owner dashboard for AI technology and security news, research, saved articles, alerts, daily briefings, and a streaming AI assistant. Run it on a trusted computer. Anyone with access to the local dashboard can use Admin and act as the configured owner.

## 1. Get the project

Install and start [Docker Desktop](https://docs.docker.com/get-docker/) on Windows or macOS, or install [Docker Engine and the Compose plugin](https://docs.docker.com/compose/install/) on Linux. Use Docker Engine 28 or newer, Compose v2.20 or newer, and Linux containers. Docker supplies Python, Node.js, and Nginx.

Download and extract the repository ZIP from GitHub, or clone it with Git. Open a terminal in the folder containing `compose.yaml`.

```sh
git clone https://github.com/YOUR-ACCOUNT/YOUR-REPOSITORY.git
cd YOUR-REPOSITORY
```

## 2. Configure the backend

Copy the example and open the new file in a text editor.

| Shell | Command |
| --- | --- |
| Windows PowerShell | `Copy-Item backend/.env.example backend/.env` |
| macOS or Linux | `cp backend/.env.example backend/.env` |

For a quick startup check, leave the defaults and go to step 3. For persistent news, owner features, and scheduled processing, set up Supabase first.

1. Create a [Supabase Free project](https://supabase.com/dashboard) with the Data API enabled. In **SQL Editor**, paste and run each file in [supabase/migrations](supabase/migrations), one at a time in ascending filename order. For an existing project, apply only missing migrations. Migration `202611290008_assistant_service_role.sql` enables the local backend to read and save assistant history.
2. In **Authentication > Users**, use **Add user > Create new user** to create an owner record for a fresh project. Copy its User UID. If you are keeping an existing project, reuse the UUID of the owner whose records you want to access. Keep the owner record in Supabase. The dashboard opens without a sign-in flow. [Supabase Auth users](https://supabase.com/docs/guides/auth/users)
3. Copy the **Project URL** from the project's **Connect** dialog into `SUPABASE_URL`. Under **Settings > API Keys**, copy the backend **Secret key** into `SUPABASE_SERVICE_ROLE_KEY`. The legacy `service_role` JWT also works. Set `LOCAL_OWNER_ID` to the User UID from step 2. Store these values in `backend/.env`. [Supabase API keys](https://supabase.com/docs/guides/getting-started/api-keys)
4. Optionally add your own free-tier `GROQ_API_KEY` for article processing and `GEMINI_API_KEY` for the assistant and reasoning. `TAVILY_API_KEY` enables per-question opt-in web research. `NVD_API_KEY` is optional for vulnerability lookups. Keep billing disabled in each provider account. Docker needs only `backend/.env`. [Backend example](backend/.env.example)

## 3. Start and verify

```sh
docker compose up --build -d --wait
docker compose ps
```

Open [the dashboard](http://localhost:18765). To check the proxy and API together, open [the health endpoint](http://localhost:18765/api/health) and look for `{"status":"ok"}`. Open **Library** to check your owner connection and **Admin** to see provider settings and usage. On a fresh project, select **Refresh feeds** in Admin to collect your first articles. With news stored, try an AI Assistant question about a collected article to check streaming and Gemini. With Groq configured and eligible articles available, enable the pipeline and check Admin for completed analysis and recorded attempts.

Set `PIPELINE_ENABLED=true` in `backend/.env` to opt into scheduled collection and analysis. Run `docker compose up -d --wait` after editing the environment so Compose applies the changes. The scheduler starts with FastAPI, runs immediately, and defaults to a 15-minute interval. Keep a single running backend per owner and set of keys so the app's quota counters and scheduling stay consistent.

```sh
docker compose down
```

Ordinary shutdown keeps the named `news_state` volume. It stores the SQLite usage and quota ledger and any provider overrides saved through Admin. Supabase stores articles, bookmarks, history, and other owner data. Keep the same Compose project name to reuse its volume, and avoid `docker compose down -v` if you want to retain local state. See [deployment and migration instructions](DEPLOYMENT.md) if you already run the platform outside Docker.

## Free-tier limits

Gemini and Groq apply provider quotas that vary by account and model. The application defaults to at most 5 attempts and 7,500 tokens per rolling minute, and 60 attempts and 80,000 tokens per UTC day, **per provider**. Assistant and scheduled jobs have lower caps. Retry attempts count, and provider cooldowns can pause requests before the local caps are reached. Adjust the caps downward to match your provider account. The dashboard can still browse stored evidence when a model is unavailable. [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) · [Groq rate limits](https://console.groq.com/docs/rate-limits)

Tavily is optional with an application cap of eight daily searches by default. Its Free plan includes 1,000 credits per month, and a basic search uses one credit. Supabase Free has its own storage and usage limits. The app provisions no billing, and general model fallback defaults to disabled. The separate Groq explanation fallback still uses the configured Groq key and its budgets. [Tavily credits](https://docs.tavily.com/documentation/api-credits) · [Supabase Free limits](https://supabase.com/pricing)

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Cannot connect to the Docker daemon | Start Docker Desktop or Docker Engine, select Linux containers, and run `docker version`. |
| Missing environment file | Copy `backend/.env.example` to `backend/.env`, then rerun startup. |
| Port 18765 is unavailable | Stop the other local program or change the published host port and both `CORS_ORIGINS` values in [compose.yaml](compose.yaml). Keep the container port at 8080 and the host binding at `127.0.0.1`. |
| API returns 403 | Use `http://127.0.0.1:18765` or `http://localhost:18765`. For manual private API requests, include `X-Local-Client: 1`. |
| Health succeeds but Library or Settings fails | Check the Supabase URL, backend secret key, migration order, and owner UUID. Health checks the API process. |
| Provider is configured but returns an error | Check its model availability and quotas in the provider console. Admin reports observed attempts. An Admin-saved key takes precedence over the matching environment key. |
| Backend or frontend never becomes healthy | Run `docker compose ps` and `docker compose logs --tail=80 backend frontend`. Keep logs local and review them before sharing. |

Nginx serves the SPA and forwards same-origin `/api` requests without buffering streaming responses. FastAPI listens on loopback in the shared container network namespace and validates the peer, Host, and browser Origin. Keep the published port local and use one Compose project per independent installation.
