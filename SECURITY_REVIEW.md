# Security review and local containment

Review date: 2026-12-29

## Source state

- Repository: `Empire340/personal-ai-assistant`
- Inspected GitHub `main`: `f8ec80a2f434786fb6b68f2e45fb03a1d94ccf1a`
- Local work branch: `codex/security-isolation`
- GitHub reported the repository as public, with one unprotected branch and no pull requests.
- The Streamlit URL redirected an unauthenticated request to Streamlit login. Its deployed commit, secrets, environment variables, and audience could not be inspected.

## Verified source findings

- The original SQLite tables for memories, messages, learning events, and settings had no user column. Store queries and exports were global.
- Authenticated identity reached the permission manager, whose own records are user-scoped, but this did not isolate the Store.
- The browser app had a fallback that treated any submitted email as a local identity when Supabase Auth was not configured.
- The app used Supabase Auth endpoints for sign-up and sign-in. Operational memory, chat, settings, learning events, backups, and exports used SQLite instead of the Supabase tables/RLS policies.
- SQLite defaults to `data/personal_ai.db`; backups also write to local files. Streamlit Community Cloud does not guarantee local file persistence.
- The two Streamlit entrypoints were identical at inspection time. No tests were present in the repository, despite an earlier report of 45 passing tests.
- A redacted custom pattern scan covered 67 commits and 232 unique Git objects. It found no matches for common API-key/token/private-key patterns or sensitive-named files. This is not an exhaustive secret scan.

## Local changes

- Browser sessions now require a Supabase-issued UUID plus an access token, or the separately verified admin session. The email-only fallback is removed.
- Each trusted browser identity gets a separate SQLite file under `data/personal_ai.db.users/`, with the filename derived from a SHA-256 hash of the identity.
- The legacy shared database is not changed or copied. Its contents have no reliable per-user ownership and remain inaccessible through the new browser storage path.
- Existing Store operations, provider choices, and the separate permission layer remain in place.
- Ten local tests cover distinct storage, messages, memories, settings, learning events, exports, backup/restore, and identity validation.

## Oracle and Supabase preparation

- Added a non-root Streamlit container with ffmpeg, a Compose stack, Caddy HTTPS reverse proxy, persistent data/certificate volumes, and an env-file template. The app command binds to `0.0.0.0:$PORT`.
- Added a SQLite online-backup/restore utility. Restore verifies integrity, writes a pre-restore safety snapshot, and requires `--confirm-replace`.
- Added an opt-in `PA_STORE_BACKEND=supabase` Store. Requests carry the user's JWT and anon key; the migration adds per-user RLS to memories, messages, learning events, and settings. SQLite remains the default.
- The Supabase path leaves Restrictions/Permissions in one local SQLite file per user. Supabase voice history and other not-yet-migrated records remain outside this migration.
- Added a two-user staging plan and three explicit choices for legacy shared rows. No legacy row is automatically assigned or removed.
- Ten Python tests pass; compile checks pass; Compose YAML parses. Docker, Podman, and Caddy are unavailable in this environment, so no container build, Caddy validation, Supabase migration execution, or live RLS test was performed.
- The current Streamlit URL still redirects unauthenticated requests to Streamlit login. The deployed commit, secrets, and runtime configuration remain unverified; this local work does not change that deployment.

## Unverified and approval-bound items

- Whether production currently has Supabase credentials configured, whether the app admits multiple people, and whether any users' data has been exposed.
- Which commit is running on Streamlit and whether `PA_DB_PATH` is overridden there.
- The ownership and safe recovery of records in any existing shared SQLite database.
- The actual Supabase production schema and policies. The checked-in SQL is not evidence that it was run.

No database migration, repository setting change, push, merge, or deployment was performed. Before production rollout, the owner must approve access/containment changes, any production migration, and the release. Data recovery requires a separate ownership decision. A staging check with two independent users must verify read, write, update, delete, export, and backup isolation before a release.
