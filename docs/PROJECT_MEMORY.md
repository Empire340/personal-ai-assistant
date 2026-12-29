# Personal AI Assistant V1 — Project Memory

Durable project handoff for Musk and future developers. This file contains no
API keys, passwords, tokens, private URLs, or database contents.

## Product direction

Personal AI Assistant V1 is Musk's personal assistant, with a web dashboard and
a phone interface as the longer-term direction. It should learn the owner's
preferences, help with chat and voice workflows, and eventually connect to
approved social and creator workflows. The current repository is a Streamlit
web app plus a Python package and CLI; the Expo/mobile client and its backend
integration are not in this repository.

The preserved product architecture separates:

1. **Intelligence** — model choice, tools, memory use, learning, judgment, and
   evaluation.
2. **Personality** — voice, style, tone, and response preferences.
3. **Restrictions and permissions** — owner-configured rules and action
   permissions.

Those are architectural boundaries for V1. The current code has a provider
abstraction, local memory/learning operations, and a SQLite-backed
`PermissionManager`; it does not yet have fully integrated versioned
Intelligence, Personality, Knowledge, and Judgment/Review Center modules.

## Decisions to preserve

- Build on the existing app and keep working chat, memory, providers, voice,
  and permission features wherever practical.
- Keep Supabase Auth for browser accounts. An email typed into the form is not
  an authenticated identity.
- Keep per-user isolation. Browser users use separate stores keyed from the
  trusted Supabase user ID; never use a shared unscoped Store for browser data.
- Do not automatically assign old shared records to a user. Ownership must be
  reviewed before any import or deletion.
- Keep model/provider selection flexible and API keys outside source control.
- `PA_STORE_BACKEND=sqlite` remains the default. The Supabase-backed Store is
  opt-in and must pass isolated staging tests before it is used with live data.
- The Supabase Store currently covers memories, messages, learning events, and
  settings. Restrictions/Permissions still lives in a separate local SQLite
  file per user. Voice history and other app records have not been migrated.
- Do not push, merge, deploy, or change production without Musk's explicit
  approval in chat.

## Current implementation map

| Area | Current files and behavior |
| --- | --- |
| Streamlit app | `app.py` and `streamlit_app.py` are matching entrypoints. |
| Assistant orchestration | `personal_ai/assistant.py` coordinates chat, memory, correction, forgetting, and provider replies. |
| Providers | `personal_ai/providers.py`; model/provider configuration is in `personal_ai/config.py`. |
| SQLite Store | `personal_ai/store.py`; the CLI keeps its owner-only database. Authenticated browser accounts get distinct hashed database paths under `data/personal_ai.db.users/`. |
| Authentication | `personal_ai/auth.py`; Supabase Auth uses `SUPABASE_URL` and `SUPABASE_ANON_KEY`. The browser session holds access/refresh tokens in memory. |
| Permissions | `personal_ai/permissions.py`; SQLite-backed and not yet moved to Supabase. |
| Optional Supabase Store | `personal_ai/supabase_store.py`, selected with `PA_STORE_BACKEND=supabase`; each REST request uses the signed-in user's JWT plus the public anon key. Supabase RLS remains the database authorization boundary. |
| Supabase schema change | `supabase/migrations/202612290001_personal_ai_store_rls.sql`; it inventories policies first and aborts before DDL on unknown permissive policies. It leaves older rows with null `user_id` unassigned and has not been applied to production. |
| Oracle hosting | `Dockerfile`, `compose.yaml`, and `Caddyfile`; app binds to `0.0.0.0:$PORT`, Caddy handles HTTPS, and named volumes persist app and certificate data. |
| Backup/restore | `scripts/sqlite_backup.py` uses SQLite's online backup API and integrity checks. Restore needs `--confirm-replace` and creates a pre-restore snapshot. |

## Local development without Muse

Clone the GitHub repository, install Python 3.12 or later, and use the normal
Python and Git tools. Muse is not part of the application runtime or build.

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -v
streamlit run app.py
```

The default model provider is `mock`, which works without an API key. Browser
sign-in needs Supabase Auth environment variables. To use a real model, set
`PA_PROVIDER`, `PA_MODEL`, and the matching provider key in the shell or
deployment environment. See `README.md` for the supported variables.

The CLI uses the local owner database:

```sh
python3 -m personal_ai.cli memories
python3 -m personal_ai.cli chat "remember that my name is Musk"
python3 -m personal_ai.cli backup
```

## Oracle run and recovery

`DEPLOYMENT.md` is the operator runbook. It covers selecting an eligible Oracle
Always Free VM, DNS and network setup, environment configuration, startup,
backups, restore, updates, and rollback. In brief:

```sh
cp .env.example .env
chmod 600 .env
# Edit .env locally on the host; do not commit it.
docker compose up -d --build
docker compose ps
```

Create a database snapshot with:

```sh
docker compose exec -T app python scripts/sqlite_backup.py create
```

Read `DEPLOYMENT.md` before restoring, changing an image, or rolling back. The
Compose app listens only on the private Compose network; Caddy publishes ports
80 and 443. SQLite files, user-specific SQLite files, and backup snapshots are
stored in the persistent `app_data` volume. Caddy certificate state is in
`caddy_data`.

Real secrets belong in the host's environment or an untracked `.env` file
created from `.env.example`. Never put secrets in this document, README,
Dockerfile, Compose file, migration, issue, or commit. Protect the host and
Docker socket because container environment values are visible to privileged
host users.

## Supabase staging and legacy rows

Before selecting `PA_STORE_BACKEND=supabase` for a live environment, follow
the four phases in `SUPABASE_STAGING_TEST_PLAN.md`: Oracle package review,
SQLite two-user isolation, Supabase policy preflight plus PostgREST two-user
checks, and separate approval gates. The migration inventories existing
policies on its four target tables. Unknown permissive policies block it before
the first schema change because PostgreSQL permissive policies OR together.

The current migration does not claim legacy rows. Musk must choose whether to
keep those rows unassigned, review and import selected rows to a verified
account, or archive and remove them. No ownership is inferred from email or
row order.

## Handoff and release status

The local development branch is `codex/security-isolation`, based on
`f8ec80a` (`Add ffmpeg for voice-note conversion`) at the recorded handoff.
Local source tests cover user isolation, Supabase Store scoping, SQLite
backup/restore, and policy-preflight ordering. Compose YAML parsing is checked
locally. A Docker engine and
Caddy executable were unavailable in the recorded environment, so image build,
container smoke tests, TLS issuance, and real Supabase RLS tests remain to be
done.

The Streamlit URL redirected an unauthenticated request to Streamlit login;
the deployed commit and runtime configuration could not be verified. Local
branch changes do not imply a production fix. Keep releases local until Musk
explicitly approves push/merge/deployment in chat.
