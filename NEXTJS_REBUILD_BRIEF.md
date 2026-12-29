# Personal AI — Next.js + FastAPI Interface Rebuild, Phase 1 (Musk approved 2026-12-29)

You (Codex) are primary implementation agent. Muse coordinates.
Musk dislikes the Streamlit framework screens (old/unadvanced cards). Rebuild
the INTERFACE only: Next.js (React) frontend + FastAPI backend. Preserve the
Python brain exactly: T-Wise personality/intelligence (personal_ai/), memory,
per-user isolation, permissions/owner rules (personal_ai/permissions.py),
Supabase auth (personal_ai/auth.py), OpenRouter provider, Fish Audio voice,
reply-for-me. Add NO safety/restriction layer of your own. Do not change
app.py/streamlit_app.py or existing personal_ai/ logic unless a tiny additive
adapter is unavoidable (prefer none). Existing test suite must stay 65/65.

## Layout (new folders only)
- `api/` — FastAPI app wrapping existing personal_ai logic.
  - `api/main.py`, `api/requirements.txt` (fastapi, uvicorn, pydantic; reuse
    stdlib personal_ai — check its imports first), `api/Dockerfile`
    (python:3.12-slim + ffmpeg, non-root, PORT env, /health).
  - Endpoints Phase 1: GET /health; POST /auth/sign-in and /auth/sign-up
    (proxy personal_ai.auth Supabase; return session/user id; never log
    passwords); GET /me (Bearer token -> validate via Supabase /auth/v1/user
    or existing helpers; reject missing/invalid); POST /chat
    {message, conversation_id?} -> Assistant reply using existing
    Assistant/Store/permissions with authenticated user_id ONLY (UUID from
    token, never client-supplied user_id); GET /conversations,
    GET /conversations/{id}/messages if Store supports it, else minimal
    list from store; GET /memories (own user only).
  - Per-user isolation: derive user_id from verified token every request;
    store path PA_DB_PATH; PA_STORE_BACKEND=sqlite default.
  - CORS for local web dev + env-configurable origin.
  - If SUPABASE_URL/ANON_KEY unset: auth endpoints return clear 503
    "auth not configured"; chat requires auth (no anonymous bypass, no
    local: fallback). PA_PROVIDER=mock must work for tests.
- `web/` — Next.js (App Router, TypeScript) frontend. Create manually
  (package.json, next.config, tsconfig, app/, components/, lib/) — do NOT
  run create-next-app interactive. Dependencies: next, react, react-dom only
  (plus typescript/@types as dev). No Tailwind requirement; hand-written CSS
  in app/globals.css is fine and preferred for reliability.
  - Pages: `/` landing; `/sign-in`; `/dashboard` (Home), `/dashboard/ai`
    (AI chat), `/dashboard/conversations`, `/dashboard/studio`,
    `/dashboard/settings`.
  - Landing: premium black/warm gold/champagne/cream/subtle pink,
    "Personal AI by TYWISE", hero "YOUR PERSONAL AI. YOUR WAY.", sub "An AI
    that learns how you think, remembers what matters and understands how
    you communicate.", Get Started (-> /sign-in) + Explore Features,
    Intelligence/Personality/Memory sections, Studio intro, example prompts
    (click -> sign-in carrying prompt), FAQ, footer. Modern cards,
    gradients, subtle animation, mobile-first responsive.
  - Sign-in: email/password -> API /auth/sign-in; store session token in
    localStorage; redirect dashboard; show errors plainly. Sign-up toggle.
  - Dashboard shell: sidebar/bottom nav Home/AI/Conversations/Studio/
    Settings; Home quick actions + recent (from API, graceful empty);
    AI chat wired to POST /chat with token, typing indicator, example
    prompts; Conversations list from API; Studio hub cards (Voice Studio
    and Reply Studio marked available-but-Phase-2 wiring, Writing/Image/
    Video/Research/Planning "Coming Soon" — no fake working states);
    Settings organised sections (Profile, Assistant Personality,
    Communication, Memory, Appearance, Privacy & Security, Permissions,
    Notifications, Account) with Phase-1 honest states.
  - API base from NEXT_PUBLIC_API_URL env, default http://localhost:8000.
  - `web/Dockerfile` (node:22-alpine, build + start, PORT env) suitable
    for Northflank. `web/.env.example`, `api/.env.example` names only.
- `tests/test_api.py` — API tests using FastAPI TestClient if available,
  else direct function/ASGI tests without extra installs if possible;
  mock provider + temp DB; cover /health, auth-not-configured 503,
  chat without token rejected, chat with mocked auth returns reply and
  isolation (user A cannot read user B conversations/memories).
  NOTE: fastapi is NOT installed in this VM and pip installs may be
  restricted — if TestClient unavailable, write tests that import api
  only when fastapi present (skip otherwise) AND a stdlib-only logic test
  for the auth/isolation helpers you extract. Report honestly.
- `REBUILD_README.md` — architecture, env var NAMES only
  (OPENROUTER_API_KEY, FISH_API_KEY, FISH_REFERENCE_ID, SUPABASE_URL,
  SUPABASE_ANON_KEY, PA_PROVIDER, PA_MODEL, PA_STORE_BACKEND, PA_DB_PATH,
  NEXT_PUBLIC_API_URL), local run steps (api uvicorn, web npm install/dev),
  Northflank deploy steps (two services, Dockerfiles, ports, volume
  /app/data for api), Phase 2 parity list (Voice, Reply, Memory UI,
  Settings wiring, admin).

## Rules
- No secrets in code/files. No merge, no push, no deploy, no production
  changes. Do not delete/destroy Streamlit code.
- Run existing suite: python3 -m unittest discover -s tests (expect 65/65
  before your new tests; report exact counts after).
- Try `cd web && npm install` only if network allows quickly; if it fails
  or is slow, at minimum syntax-check TSX/JSON by inspection and report
  build unverified. Do not spend >10 min on npm.
- Screenshot if a renderer is available; otherwise state plainly.
- Final report: files created, what works, stubbed/Coming Soon, test
  results, how to run, next steps.
