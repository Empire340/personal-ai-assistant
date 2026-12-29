# Oracle Cloud hosting runbook

This prepares the app for a single Oracle Cloud VM. It does not create cloud
resources or change the current deployment. The app uses the existing Supabase
Auth flow and defaults to the existing per-user SQLite Store.

## 1. Prepare the host

1. In Oracle Cloud, choose an Always Free eligible VM shape available in the
   tenancy's home region. Check current tenancy limits, regional capacity, and
   the exact Always Free eligibility shown in the console; capacity and eligible
   shapes can vary by region.
2. Use a supported Linux image and install Docker Engine plus the Docker Compose
   plugin using that distribution's current official instructions.
3. Assign a reserved public IPv4 address. Point the chosen DNS A record at it
   and wait for DNS propagation before starting Caddy.
4. Allow inbound TCP 80 and 443 in the OCI security list or network security
   group. Permit SSH only from the operator's known source or through OCI
   Bastion. Ensure the host firewall agrees with those ports.
5. Check that the VM can reach Supabase and any configured model/voice APIs.

## 2. Configure and start

From the repository on the VM, prepare environment variables:

```sh
cp .env.example .env
chmod 600 .env
```

Edit `.env` on the host. Set `APP_DOMAIN` to the DNS name, `APP_VERSION` to the
source commit/tag, `PA_STORE_BACKEND=sqlite`, the selected `PA_PROVIDER`, and
only the keys for services the app uses. Set `SUPABASE_URL` and
`SUPABASE_ANON_KEY` for existing account sign-in. Do not add a Supabase
service-role key. Keep the real `.env` out of source control and backups that
are accessible to ordinary users.

The app process receives these secrets as environment variables. Docker
environment values can be read by privileged host users and may appear in
container inspection output; protect host access and the Docker socket. Do not
print `docker compose config` where its output could be captured.

Start it:

```sh
docker compose up -d --build
docker compose ps
docker compose logs --tail=100 app caddy
```

Check `https://<APP_DOMAIN>/_stcore/health` and sign in with a staging account.
Verify that browser auth uses Supabase and that two accounts cannot see each
other's memories or chat. Keep app port 8501 private to the Compose network;
public traffic enters through Caddy on 80/443.

## 3. Persistent data and backups

Compose creates persistent `app_data`, `caddy_data`, and `caddy_config`
volumes. SQLite data and the app's per-user database files are under
`/app/data`; Caddy certificate state is in `caddy_data`.

Create a consistent SQLite backup while the app is running:

```sh
docker compose exec -T app python scripts/sqlite_backup.py create
```

The backup script uses SQLite's online backup API for `personal_ai.db` and
each `personal_ai.db.users/*.db`, then runs `PRAGMA integrity_check`. It writes
a timestamped directory under `/app/data/backups`. Copy that directory off the
VM to protected storage and encrypt it there. The backups contain user data.
Back up `.env` separately through the operator's protected secret process, not
inside the database archive.

For example, after noting the timestamp printed by the command:

```sh
mkdir -p ./offhost-backups
docker compose cp app:/app/data/backups/<timestamp> ./offhost-backups/
```

## 4. Restore SQLite data

Copy the chosen backup directory back to `/app/data/backups` through
`docker compose cp`, then stop the app. The restore command first makes a
pre-restore backup of current databases, verifies the selected snapshot, and
requires the explicit `--confirm-replace` flag. It replaces the database set
with the selected snapshot.

```sh
docker compose cp ./offhost-backups/<timestamp> app:/app/data/backups/
docker compose stop app
docker compose run --rm --no-deps app python scripts/sqlite_backup.py restore \
  /app/data/backups/<timestamp> --confirm-replace
docker compose up -d app
docker compose ps
```

Check the app health endpoint and sign in before removing any pre-restore
backup. The command does not restore Supabase data; Supabase backup and point
in time recovery are managed in that project.

## 5. Update and roll back the app image

Before every update, create and copy off a fresh SQLite backup. Check out the
intended source commit on the VM, set a unique `APP_VERSION` in `.env`, and
build/start that image:

```sh
docker compose build app
docker compose up -d app
docker compose ps
docker compose logs --tail=100 app
```

Verify the health endpoint and sign-in, memory, chat, and voice flows. Keep the
previous image tag and source commit. To roll back code, set `APP_VERSION` to
the previous tag and run `docker compose up -d app`, then check health and
sign-in again. The SQLite schema is opened by the app at startup; keep the
pre-update backup so data can also be restored if a later app version changes
its local schema. Do not assume an app rollback reverses a database migration.

## 6. Supabase Store option

`PA_STORE_BACKEND=supabase` is an opt-in staging feature. It requires applying
`supabase/migrations/202612290001_personal_ai_store_rls.sql` to an isolated
Supabase staging project and completing Phases A through C in
`SUPABASE_STAGING_TEST_PLAN.md`.

Before any migration, inspect the `pg_policies` inventory query at the top of
the SQL file for `memories`, `messages`, `app_learning_events`, and
`app_settings`. The migration's preflight permits only the exact old
`own memories` and `own messages` predicates from this repository and its own
exact owner-scoped policies. It raises an exception before the first schema
change if it finds any other permissive policy. Stop and review that policy;
do not drop, rename, or bypass it to make the migration pass. This catches
permissive policies that PostgreSQL would OR together with the new policies.

Phase D keeps approval separate: staging success is not merge approval, merge
approval is not production-migration approval, and migration approval is not
deployment approval. Inspect production policies again immediately before any
production migration. The Permissions manager remains per-user local SQLite in
this version.

## Before production approval

The deployment is ready for owner review after a specific Oracle VM, DNS name,
secrets, source commit, tested restore point, and operator account are prepared
and the staging checks pass. Production migration and deployment each require
their own explicit Musk approval. Deploying to Oracle or changing the current
production deployment still requires Musk's explicit approval.
