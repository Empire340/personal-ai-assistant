# Personal AI Assistant — Next.js + FastAPI Rebuild (Phase 1)

Musk approved 2026-12-29: replace Streamlit framework screens (old cards
look) with a modern interface. Interface only — the Python brain in
`personal_ai/` (T-Wise, memory, per-user isolation, owner permissions,
Supabase auth, OpenRouter, Fish Audio, reply-for-me) is preserved.
Streamlit app (`app.py`) untouched; no merge/deploy without Musk approval.

Built in parallel: **Codex = `web/` Next.js frontend, Muse = `api/`
FastAPI backend**, against one shared API contract.

## Architecture
- `web/` Next.js (App Router, TypeScript): landing, sign-in, dashboard
  Home/AI/Conversations/Studio/Settings. Black/warm gold/champagne/cream/
  subtle pink, mobile-first.
- `api/` FastAPI: thin HTTP layer (`api/main.py`) over stdlib core
  (`api/core.py`) wrapping `personal_ai`. Identity only from verified
  Supabase token; private SQLite file per user; owner PermissionManager
  attached as in app.py; chat never gated.
- Endpoints: `GET /health`, `POST /auth/sign-in`, `POST /auth/sign-up`,
  `GET /me`, `POST /chat`, `GET /conversations`, `GET /memories`.

## Env vars (names only — values in host secret store)
API: `PORT`, `PA_PROVIDER` (openrouter), `PA_MODEL` (openrouter/free),
`PA_STORE_BACKEND` (sqlite), `PA_DB_PATH` (/app/data/personal_ai.db),
`PA_CORS_ORIGINS`, `OPENROUTER_API_KEY`, `FISH_API_KEY`,
`FISH_REFERENCE_ID`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`.
Web: `NEXT_PUBLIC_API_URL`, `PORT`.

## Run locally
```bash
# API (repo root)
python3 -m venv .venv && .venv/bin/pip install -r api/requirements.txt
PA_PROVIDER=mock .venv/bin/uvicorn api.main:app --port 8000
# Web
cd web && npm install && NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```
Without Supabase env, auth returns 503 by design (no anonymous bypass);
chat/memory logic is covered by tests with mock provider.

## Northflank deploy (later, Musk approval)
Two Sandbox services from this repo/branch: `api` (Dockerfile
`api/Dockerfile`, build context repo root, port 8000, volume at /app/data,
secret env vars above, CORS origin = web URL) and `web` (Dockerfile
`web/Dockerfile`, port 3000, `NEXT_PUBLIC_API_URL` = api public URL).

## Phase 2 parity
DONE locally 2026-12-29: Voice Studio (Fish Audio + ffmpeg mp3/ogg/m4a, emotion tags, Discord webhook), Reply Studio, Layout A ChatGPT Clean + Red & White, Musk AI orb logo lockup in brand (app naming elsewhere unchanged per Musk), landing info sections, dead-card audit (web/AUDIT.md). Still: Memory UI
(edit/forget), Settings wiring (personality/communication/permissions),
admin, Supabase store backend (Phase C RLS), streaming chat, custom domain.
Studio Writing/Image/Video/Research/Planning stay "Coming Soon" until real.
