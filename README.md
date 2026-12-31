# Personal AI Assistant

A Streamlit browser app and command-line interface for chat, personal memory,
and backups. The same app can run locally or on Streamlit Community Cloud.

## Project continuity

See [docs/PROJECT_MEMORY.md](docs/PROJECT_MEMORY.md) for the durable V1
architecture, decisions, current implementation boundaries, and instructions
for running and operating the project without Muse. Hosting and recovery steps
are in [DEPLOYMENT.md](DEPLOYMENT.md); the two-user Supabase staging checklist
is in [SUPABASE_STAGING_TEST_PLAN.md](SUPABASE_STAGING_TEST_PLAN.md).

## Open the interface

From this project directory, install the UI dependency and start the app:

```bash
python3 -m pip install -r requirements.txt
streamlit run app.py
```

Open **http://localhost:8501** in a browser. The CLI keeps using
`data/personal_ai.db`. Authenticated browser accounts each use a separate
SQLite file under `data/personal_ai.db.users/`, named from a one-way hash of
the Supabase user ID.

Browser sign-in requires `SUPABASE_URL` and `SUPABASE_ANON_KEY`. If Supabase
Auth is not configured, account sign-in is disabled instead of accepting an
unverified email as an identity. A new sign-up that requires email
confirmation does not get an app session until the person signs in.

The old shared `data/personal_ai.db` file is left untouched and is not copied
into any account store. It may contain records from multiple people, so do
not assign or import those records to an account without reviewing ownership.
This per-account SQLite storage is an isolation step; it is not durable
production storage on Streamlit Community Cloud. The app still needs an
approved migration to an authenticated, RLS-protected Supabase data store.

Docker Compose architecture, routing, backup/restore, and rollback instructions
for the Next.js web and FastAPI API services are in [DEPLOYMENT.md](DEPLOYMENT.md).
An opt-in Supabase Store implementation is available with
`PA_STORE_BACKEND=supabase`; it is off by default and needs the additive SQL
migration plus the two-user checks in [SUPABASE_STAGING_TEST_PLAN.md](SUPABASE_STAGING_TEST_PLAN.md)
before it is used outside an isolated staging project. In this mode, browser
Permissions and owner rules use Supabase tables behind RLS, including for
the verified admin (a Supabase Auth user with the admin email). The separate
Streamlit admin-password identity has no Supabase JWT, so in Supabase mode it
fails explicitly instead of silently falling back to SQLite.

The default provider is **mock**. It works offline, and its replies are clearly
labeled in the Connection panel as demo replies. It is not the owner's AI.
Chat, memory, and backup screens can be opened without an API key or API usage.

## V8: connect a real model

The OpenAI provider is implemented and selected through environment variables.
When ready, set the owner's chosen model and API key in the same shell used to
launch Streamlit:

```bash
export PA_PROVIDER=openai
export PA_MODEL=your-model-name
export OPENAI_API_KEY=your-api-key
streamlit run app.py
```

The key is read from the environment, not displayed in the interface. If the
provider is selected but the model or key is missing, the app shows the missing
configuration instead of failing during startup. No model call is made until a
chat message is submitted.

## CLI

The command-line interface works with Python's standard library:

```bash
python3 -m personal_ai.cli chat "remember that my name is Musk"
python3 -m personal_ai.cli memories
python3 -m personal_ai.cli chat "what is my name?"
python3 -m personal_ai.cli backup
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `PA_DB_PATH` | `data/personal_ai.db` | SQLite database location |
| `PA_PROVIDER` | `mock` | `mock`, `gemini` (Gemini Flash-Lite primary, Cloudflare then Groq then OpenRouter fallback), `cloudflare`, `groq`, `openai`, or `openrouter` |
| `PA_MODEL` | — | Model name; Gemini defaults to `gemini-3.5-flash-lite`, Cloudflare to `@cf/google/gemma-4-26b-a4b-it`, Groq to `openai/gpt-oss-20b`, OpenRouter to `openrouter/free` |
| `OPENAI_API_KEY` | — | OpenAI key, read from the environment |
| `GEMINI_API_KEY` | — | Gemini key (primary chat provider) |
| `CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_API_TOKEN` | — | Cloudflare Workers AI (second chat provider; both required) |
| `GROQ_API_KEY` | — | Groq key (third, fast fallback) |
| `OPENROUTER_API_KEY` | — | OpenRouter key (last fallback) |
| `SUPABASE_URL` | — | Supabase project URL for browser authentication |
| `SUPABASE_ANON_KEY` | — | Public Supabase key for browser authentication |
| `PA_STORE_BACKEND` | `sqlite` | `sqlite` (default) or staging-only `supabase` |

## Owner direction 2026-12-26
Integrate into Musk's apps/social media, learn how he chats there, eventually reply/act in his style in those areas. Phone interface first.
