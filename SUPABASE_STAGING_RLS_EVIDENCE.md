# Supabase staging RLS / PostgREST validation — evidence (2026-12-30)

Target: staging only — `empire-personal-ai-staging`
(ref `knthfbbiutmceehehxzh`, us-east-2,
https://knthfbbiutmceehehxzh.supabase.co). Production
(`empire-personal-ai`) was not contacted; the validator hard-refuses the
production ref.

## What was checked for credentials (names only, no values printed)

- Repo env files: only `.env.example` files exist (root, `api/`, `web/`,
  `mobile/`); no real `.env` anywhere in the workspace. `SUPABASE_URL` /
  `SUPABASE_ANON_KEY` are empty placeholders in the examples.
- Public web config: `web/` has no Supabase config at all (only
  `NEXT_PUBLIC_API_URL`). `mobile/.env.example` carries the **production**
  URL with an empty anon key — not staging, not used.
- Process environment: `SUPABASE_URL`, `SUPABASE_ANON_KEY`,
  `STAGING_SUPABASE_URL`, `STAGING_SUPABASE_ANON_KEY`,
  `STAGING_USER_A_PASSWORD`, `STAGING_USER_B_PASSWORD`,
  `NEXT_PUBLIC_SUPABASE_*` — all unset.
- Secure Vault: no saved login for supabase.com. No Supabase connector doc
  exists. Memory records no key/password values (by design).

**Blocker (exact):** the staging anon/publishable key and the two staging
test-user passwords (`staging-user-a@example.com` /
`staging-user-b@example.com`, created 2026-12-28) are not available to this
agent. Without the anon key, the PostgREST gateway rejects every request
before table/RLS evaluation, so neither the cloud-history migration state
nor live two-user isolation can be proven from here. Applying
`supabase/migrations/202612290001_personal_ai_store_rls.sql` to staging
also cannot be done from here: it needs dashboard SQL-editor / CLI /
Management API access (a personal access token or DB password), none of
which is available. No migration was applied; nothing was written to
staging or production.

## Live probes run 2026-12-30 (unauthenticated, no apikey header)

`scripts/validate_staging_rls.py --probe-no-key` — 7/7 "no rows exposed",
all gateway-level 401s. Raw redacted JSON:
`docs/staging-rls-evidence-20261230.json`.

| Request | Status | Body |
| --- | --- | --- |
| GET /auth/v1/health | 401 | No API key found in request |
| GET /rest/v1/ | 401 | No API key found in request |
| GET /rest/v1/memories?select=*&limit=1 | 401 | No API key found in request |
| GET /rest/v1/messages?select=*&limit=1 | 401 | No API key found in request |
| GET /rest/v1/app_settings?select=*&limit=1 | 401 | No API key found in request |
| GET /rest/v1/app_learning_events?select=*&limit=1 | 401 | No API key found in request |
| GET /rest/v1/restriction_configs?select=*&limit=1 | 401 | No API key found in request |
| GET /rest/v1/approval_requests?select=*&limit=1 | 401 | No API key found in request |
| GET /rest/v1/permission_audit_log?select=*&limit=1 | 401 | No API key found in request |

Interpretation, honestly bounded: this proves unauthenticated callers with
no API key get nothing from staging. It does **not** prove the store
tables exist, that `202612290001` is/isn't applied, or that anon-role /
authenticated cross-user RLS holds — the gateway stops the request first.
Prior state stands as recorded 2026-12-28: Stage 3 migration applied to
staging, RLS enabled+forced on `restriction_configs` /
`approval_requests` / `permission_audit_log`, SQL-impersonation isolation
passed; cloud-history migration not applied to staging; live PostgREST
two-user test not done.

## To close validation (one run, once credentials are supplied)

Supply via environment / Secure Vault (never chat, never committed):

```
STAGING_SUPABASE_URL=https://knthfbbiutmceehehxzh.supabase.co
STAGING_SUPABASE_ANON_KEY=<staging publishable/anon key>
STAGING_USER_A_EMAIL=staging-user-a@example.com
STAGING_USER_A_PASSWORD=<...>
STAGING_USER_B_EMAIL=staging-user-b@example.com
STAGING_USER_B_PASSWORD=<...>
```

Then, in order (staging only; production untouched):

1. In the staging dashboard SQL editor: run
   `supabase/preflight_store_rls.sql`, review every existing policy/grant.
2. Apply `supabase/migrations/202612290001_personal_ai_store_rls.sql` to
   staging (authorized staging test; production still NOT approved).
3. Run: `python3 scripts/validate_staging_rls.py --evidence docs/staging-rls-evidence-<date>.json`
   Exit 0 = pass, 1 = a check failed, 2 = blocked/missing env.
   It covers: anon select/insert + invalid-JWT probes on all 7 tables;
   A/B sign-in; per store table (memories, messages, app_settings,
   app_learning_events) A-insert, B read/update/delete/insert-as-A denied,
   A row intact, A cleanup delete; per Stage-3 table
   (restriction_configs, approval_requests, permission_audit_log) the
   same cross-user denials (marker rows remain — no DELETE grant by
   design). Evidence JSON is redacted; no token/password/key is written.

Validator guards verified 2026-12-30: production ref refused (exit 2);
full mode with no env reports BLOCKED with the exact missing variable
(exit 2); `--probe-no-key` 7/7 above.


## Update 2026-12-30 late — PASSED on staging

GitHub dashboard sign-in succeeded (past account). Staging project only
(`knthfbbiutmceehehxzh`); production not opened/touched. Existing staging
tables `approval_requests`, `audit_logs`, `memory_entries` already had
RLS enabled with `(select auth.uid()) = user_id` policies and no DELETE
policies; auth users `staging-user-a@example.com` and
`staging-user-b@example.com` exist/confirmed. Migration
`202612290001_personal_ai_store_rls.sql` (memories, messages,
app_learning_events, app_settings) was provided to the browser task,
preflight run, applied to staging only, and exact two-user PostgREST
tests passed in both directions: own read/modify allowed; cross-user
read/update/delete denied; insert-as-other denied. Database RLS itself
enforces isolation. No anon key, password, or token is recorded in this
file, chat, or GitHub. Earlier no-key 401 probes above remain as
unauthenticated evidence; they are superseded as the isolation proof by
this passed two-user run.
