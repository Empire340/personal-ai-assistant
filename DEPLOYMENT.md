# Docker Compose operations for Next.js + FastAPI

This Compose stack mirrors the current Northflank service split: a Next.js web
container, a FastAPI API container, and Caddy as the public TLS entry point.
It is intended for local operation or a single Docker host. It does not change
or deploy the Northflank services.

## Services and routing

- `web` serves the Next.js UI on the private Compose network at port 3000.
- `api` serves FastAPI on the private Compose network at port 8000. Caddy maps
  `/api/*` to the API and removes the `/api` prefix. The web bundle calls the
  same-origin `/api` base, so browser requests do not need cross-origin access.
- `caddy` publishes ports 80 and 443 and routes all other requests to `web`.
- Compose healthchecks cover `/` on Next.js, `/health` on FastAPI, and Caddy's
  config validation. Caddy waits for the application services to become healthy.

Neither application container publishes a host port. The API stays private to
the Compose network, and existing API authentication and admin authorization
remain enforced by FastAPI.

## Configure and start

Create the local Compose settings and API environment file:

```sh
cp .env.example .env
cp api/.env.example api/.env
chmod 600 .env api/.env
```

Set `APP_DOMAIN` in `.env` to the host name served by Caddy. Put API runtime
settings and required provider/auth credentials in `api/.env` using the
variable names shown in `api/.env.example`. Keep both files out of source
control and do not put credentials in Compose YAML, build args, or image tags.
For a publicly reachable host, point DNS at it and allow inbound TCP 80/443
and UDP 443 if HTTP/3 is wanted.

Build and start the stack:

```sh
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 web api caddy
```

Check `https://<APP_DOMAIN>/api/health`, then sign in and verify dashboard,
chat, memory, and enabled studio flows. With the default `APP_DOMAIN=localhost`,
use `http://localhost/api/health` for local HTTP checks.

## Persistent data and backups

`api_data` persists FastAPI's SQLite database at `/app/data/personal_ai.db`,
per-user databases in `/app/data/personal_ai.db.users`, and backup snapshots in
`/app/data/backups`. `caddy_data` stores TLS certificates and Caddy state;
`caddy_config` stores Caddy's configuration state. The web container is
stateless.

Create a consistent SQLite snapshot through SQLite's online backup API:

```sh
docker compose exec -T api python /app/scripts/sqlite_backup.py create
```

The command prints the timestamped snapshot path. Copy that directory off the
host to protected storage and encrypt it there; it contains user data. Keep
`api/.env` separately in the operator's protected secret storage. For example:

```sh
mkdir -p ./offhost-backups
docker compose cp api:/app/data/backups/<timestamp> ./offhost-backups/
```

Back up Caddy state if retaining existing certificates across host recovery is
important. Do not include `api/.env` in a database archive.

## Restore SQLite data

Copy the selected snapshot back, stop the API, and run the verified restore.
The command checks the snapshot integrity, creates a pre-restore safety copy,
and requires `--confirm-replace` before replacing databases.

```sh
docker compose cp ./offhost-backups/<timestamp> api:/app/data/backups/
docker compose stop api
docker compose run --rm --no-deps api python /app/scripts/sqlite_backup.py restore \
  /app/data/backups/<timestamp> --confirm-replace
docker compose up -d api
docker compose ps
```

Check `/api/health` and sign in before removing any safety copy. This restores
only local SQLite data; it does not restore Supabase Auth or any Supabase data.

## Update and roll back

Before updating, create and copy off a fresh SQLite backup. Record the current
web/API image tags. Set `WEB_VERSION` and `API_VERSION` in `.env` to unique
build identifiers, then build and start the intended source revision:

```sh
docker compose build web api
docker compose up -d web api
docker compose ps
docker compose logs --tail=100 web api
```

Validate health, sign-in, memory, chat, and the studio features in use. For a
code rollback, set `WEB_VERSION` and `API_VERSION` back to the recorded tags
and run:

```sh
docker compose up -d web api
docker compose ps
```

Check health and sign-in again. Restore the pre-update SQLite snapshot only if
the prior code is incompatible with the current data. A code rollback does not
reverse database changes. `docker compose down` preserves named volumes;
`docker compose down -v` deletes application data and Caddy state and should
not be used as a routine rollback step.

## Supabase Store option

`PA_STORE_BACKEND=supabase` remains an opt-in staging feature. Apply
`supabase/migrations/202612290001_personal_ai_store_rls.sql` and
`supabase/migrations/202612300002_personal_ai_permissions_rls.sql` only to
an isolated staging project and complete `SUPABASE_STAGING_TEST_PLAN.md`
before considering it for a live project. With the Supabase backend,
permissions and owner rules are durable in Supabase too
(restriction_configs / approval_requests / permission_audit_log behind
RLS, bound to the user's JWT; no service-role key).
