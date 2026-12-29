# Phase B — Two-User SQLite Isolation (preparation, local only)

Status 2026-12-29: local preparation done. Oracle waits (Musk funding card).
No merge / deploy / push / main change. Supabase Store NOT enabled; SQLite default.

## Local evidence (this working copy)
- `python3 scripts/phase_b_two_user_isolation.py` → **14/14 PASS**
  memory, chat, distinct private DB files (UUID not in path), record-ID
  set_status/edit, forget, export, settings, permissions, account switching
  A→B→A, stale `local:`/`email:` session rejection, UUID-without-token
  rejection, UUID+token acceptance.
- `python3 -m unittest discover -s tests` → **65/65 OK**
  (incl. updated `test_streamlit_permissions_wiring.py` for branch stricter auth)
- Note: export check scopes to memories+messages; `learning_events` logs the
  owner's own forget-query text — not cross-user leakage.

## Remaining Phase B (needs real deployment, e.g. Oracle staging)
1. Two independent Supabase Auth test accounts sign in through the real UI.
2. Each: remember a distinct fact, chat, export JSON — verify no cross-data.
3. Account switching in same browser: sign out/in as other user, verify
   assistant rebinds (app.py closes old store on identity change).
4. Record-ID probe via UI/API if exposed.
5. Confirm `PA_STORE_BACKEND` unset/sqlite; Supabase migration + RLS = Phase C.

## Blockers
- Oracle card verification (Musk, funding card first) → VM/DNS/.env.
- Docker runtime proof still needs a Docker host (none on this VM).
- Changes here are local-only in `~/workspace/phase-b-work/`; pushing the
  updated wiring test + Phase B script to `codex/security-isolation`
  needs Musk's approval.
