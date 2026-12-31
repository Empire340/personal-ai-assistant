# Priorities 1, 2, 4 — status and next steps (2026-12-30)

Preview stays running. No main, merge, production deploy/migration.

## 1. Live staging RLS — PASSED (2026-12-30, staging only)

GitHub sign-in to Supabase dashboard succeeded; staging project
`empire-personal-ai-staging` (ref `knthfbbiutmceehehxzh`) only was used,
production untouched. Preflight reviewed existing policies, migration
`202612290001_personal_ai_store_rls.sql` applied to staging only, and
exact two-user PostgREST tests passed: each user read/modified own
records; cross-user read/update/delete and insert-as-other were denied,
in both directions. No keys/passwords recorded here or in GitHub.

Historical blocker (now resolved) and repeat-run flow:

Secure entry flow for Musk (never chat/GitHub/prompts):
1. Parent agent sends Secure Vault card for https://supabase.com/dashboard
   (Musk enters his Supabase dashboard login there), OR Musk enters
   staging values into Northflank/VM env via secure page:
   `STAGING_SUPABASE_ANON_KEY`, `STAGING_USER_A_PASSWORD`,
   `STAGING_USER_B_PASSWORD` (emails staging-user-a/b@example.com,
   URL https://knthfbbiutmceehehxzh.supabase.co).
2. With dashboard access: staging project only → SQL editor →
   `supabase/preflight_store_rls.sql`, review policies/grants.
3. Apply `supabase/migrations/202612290001_personal_ai_store_rls.sql`
   to **staging only**.
4. Run `python3 scripts/validate_staging_rls.py --evidence docs/staging-rls-evidence-<date>.json`
   — A own read/modify, A cannot read/update/delete B, A cannot
   insert-as-B, reverse, anon/invalid-JWT probes, redacted HTTP evidence.
   Exit 0 pass / 1 fail / 2 blocked. Validator hard-refuses production.

## 2. Durable cloud history — plan, staging-only test, no blind switch

Current: per-user SQLite on Northflank ephemeral storage; redeploy can
erase history/memories/permissions. Code ready: `PA_STORE_BACKEND=supabase`
uses caller's own JWT + anon key, no service-role, user_id filters on
top of RLS, sanitized 503 on mismatch (no silent SQLite fallback).
See CLOUD_HISTORY_SWITCH.md.

Sequence (each step owner-approved):
1. ✅ RLS test closed on staging (above).
2. Point a **staging API** at staging Supabase + `PA_STORE_BACKEND=supabase`;
   two users chat, redeploy/restart API, confirm history survives,
   stays private, delete-one/delete-all owner-only.
3. Backup/restore drill on staging: export each user's rows with their
   JWT (or pg_dump staging), restore into a scratch staging schema/project,
   re-run validator; record timings. Supabase PITR/backup tier checked
   in dashboard before relying on it — do not assume free-tier backups.
4. Production preflight + legacy NULL-user row decision with Musk.
5. Production backup/snapshot, migration, env switch, redeploy,
   two-user verify, redeploy again verify persistence. Rollback:
   `PA_STORE_BACKEND=sqlite` + redeploy (cloud rows untouched).
6. Permissions/owner rules: durable Supabase backend implemented
   (SupabasePermissionManager + migration 202612300002); staging
   persistence/isolation test still required before production switch
   needed before calling persistence complete.

## 4. Public API docs — secured

Inspection: `/docs`, `/redoc`, `/openapi.json` were public and enumerated
all routes incl. 20+ `/admin/*` operations and request schemas. Not an
auth bypass (routes still 401/403), but unnecessary internal disclosure
for a private product. Fix staged: docs/openapi/redoc **off by default**,
local opt-in `PA_ENABLE_API_DOCS=1` only. Regression test asserts 404
for all three; public paths now only `/health`, `/auth/*`.
