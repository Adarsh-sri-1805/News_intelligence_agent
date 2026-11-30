# Local production build

Run from a trusted computer. Use Supabase Free for storage and keep provider billing disabled. This application uses the same fixed owner for all local access.

1. Apply the SQL migrations and configure the backend following [README](README.md).
2. Start the API from `backend/` with the virtual environment interpreter using `python -m app`. It listens on `127.0.0.1:8000` without trusting forwarded client headers.
3. From `frontend/`, run `npm ci`, `npm run build`, and `npm run preview`. The included local preview listens on `127.0.0.1:5173` and forwards `/api` to FastAPI. Use `npm.cmd` in Windows PowerShell if required.
4. Open `http://127.0.0.1:5173`. Leave the API running when you need scheduled collection. Keep the SQLite quota ledger on a writable persistent path.

A production frontend build can also be served by a local static server that provides SPA fallback and a loopback proxy for `/api`. Do not publish either server, forward its ports, or expose it through a public tunnel.

