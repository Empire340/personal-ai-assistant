# Oracle / Docker validation — Musk AI

Date: 2026-12-30. Scope: local static validation only.
**No Oracle VM was validated.** The Dec 29 Oracle signup failed
("unable to create your account", support incident **261229-000444**, no
account created). Nothing here bypasses that; these commands run only after
Musk has a working Oracle account/VM and approves deployment. Northflank
remains the live deployment; main is untouched, branch is
`codex/security-isolation`.

## 1. Local validation performed (this machine, 2026-12-30)

- `compose.yaml` parsed with Python PyYAML: **valid**. Services: `app`,
  `caddy`. Volumes: `app_data`, `caddy_data`, `caddy_config`.
- Docker is **not installed locally**, so no `docker compose config`,
  build, or run was performed. Image builds are unproven.
- Referenced files all exist: `requirements.txt`, `app.py`,
  `api/requirements.txt`, `personal_ai/`, `api/`, `web/package.json`,
  `web/public/`, `Caddyfile`, `.env.example`,
  `scripts/sqlite_backup.py`, `scripts/phase_b_two_user_isolation.py`.
- `python3 scripts/phase_b_two_user_isolation.py` → **14/14 checks passed**
  (memory/chat/export/settings/permissions isolation, account switching,
  stale-session rejection). Local SQLite + mock provider only.

## 2. Gaps found — fix before any Oracle deploy

1. **BLOCKER: `compose.yaml` deploys only the old Streamlit app** (`app`
   from root `Dockerfile`, port 8501) + Caddy. There are **no `web`
   (Next.js, `web/Dockerfile`, 3000) or `api` (FastAPI, `api/Dockerfile`,
   8000) services**, so compose as-is does not reproduce the current live
   Northflank Next.js + FastAPI app. Proposed (not yet applied) services:

   ```yaml
   api:
     build: { context: ., dockerfile: api/Dockerfile }   # context MUST be repo root
     restart: unless-stopped
     env_file: [.env]
     environment: { PORT: "8000", PA_DB_PATH: /app/data/personal_ai.db }
     expose: ["8000"]
     volumes: [app_data:/app/data]
     init: true
     security_opt: ["no-new-privileges:true"]
   web:
     build:
       context: ./web
       dockerfile: Dockerfile
       args: { NEXT_PUBLIC_API_URL: "https://api.<APP_DOMAIN>" }  # baked at build time
     restart: unless-stopped
     environment: { PORT: "3000" }
     expose: ["3000"]
     depends_on: [api]
     init: true
     security_opt: ["no-new-privileges:true"]
   ```

   and a two-site `Caddyfile` (`<APP_DOMAIN>` → `web:3000`,
   `api.<APP_DOMAIN>` → `api:8000`). Decide with Musk whether Streamlit
   `app` stays as backup or is dropped; do not run both against the same
   `app_data` volume without testing.
2. **Caddyfile** routes one domain to `app:{$PORT}` only — no API/web
   routing (see above). `APP_DOMAIN` has no default in compose, so a
   missing value gives a blank site address and Caddy fails to start.
3. **Env documentation split**: root `.env.example` (the one compose uses)
   lacks `PA_CORS_ORIGINS`, `NEXT_PUBLIC_API_URL`, `CLOUDFLARE_ACCOUNT_ID`,
   `CLOUDFLARE_API_TOKEN`, `PA_IMAGE_*`, `PA_FAST_MODELS`, and the
   `PA_*` timeout/cache tuning names that `api/.env.example` lists; code
   also reads `ADMIN_PASSWORD` and `OPENAI_MODEL`, listed in neither.
   Full name list in §5. `PORT` is reused by all three images — set it
   per-service, not once globally, once web/api are added.
4. **`web/Dockerfile`**: no `web/package-lock.json`, so `npm install` is
   non-reproducible (no `npm ci`); no `web/.dockerignore` (a local
   `node_modules`/`.next` would enter the build context); runner copies
   full `node_modules` + `.next` (no Next `standalone` output), runs as
   **root**, and has **no HEALTHCHECK** (root and api Dockerfiles do).
5. **Root `Dockerfile`** `COPY . .` copies `web/`, `mobile/`, `website/`,
   tests into the Streamlit image (`.dockerignore` excludes `.env*`,
   `data/`, `*.db` — good — but not those trees). `requirements.txt` is
   only `streamlit>=1.37`, unpinned above.
6. **`api/Dockerfile`** downloads the u2netp model at build time (needs
   outbound internet on the VM; SHA-256 is pinned — good). It does **not**
   copy `scripts/`, so `scripts/sqlite_backup.py` and the two-user script
   are absent from the api image; backup commands below assume the
   Streamlit `app` image (or run the script on the host). It also does
   not set `PA_DB_PATH` (config default `/app/data/personal_ai.db` is
   correct only if the `app_data` volume is mounted there).
7. **Compose hardening**: `caddy` `depends_on: app` without
   `condition: service_healthy`; no resource limits or log rotation;
   floating image tags (`caddy:2-alpine`, `python:3.12-slim-bookworm`,
   `node:22-alpine`) and `>=` pip pins — builds are not reproducible.
   Good already: non-root (10001) in root/api images,
   `no-new-privileges`, `init: true`, app port not published publicly.
8. **Backups** cover SQLite only; `caddy_data` (certificates) is not
   backed up, and backups sit in the same volume until copied off-host.
9. `DEPLOYMENT.md` describes the Streamlit-only setup; it has no clone
   command, Docker install steps, or streaming/websocket checks.

## 3. VM prerequisites (once Oracle account exists)

- Always Free eligible shape in the tenancy home region (check console
  eligibility/capacity; ARM vs x86 both untested for these images —
  `onnxruntime`/`numpy` wheels must exist for the chosen arch).
- Ubuntu 24.04 LTS image, reserved public IPv4.
- OCI security list / NSG inbound: TCP 22 (operator IP only), 80, 443;
  UDP 443 (HTTP/3). Host firewall must agree (Oracle Ubuntu images ship
  restrictive iptables — check `sudo iptables -L`).
- DNS A records → reserved IP, propagated **before** first Caddy start:
  `<APP_DOMAIN>` and (if web/api split) `api.<APP_DOMAIN>`.
- Outbound HTTPS to Supabase, OpenRouter, Fish Audio, Cloudflare,
  GitHub (clone + u2netp model download at api build time).

## 4. Install Docker + clone (exact commands, Ubuntu 24.04)

```sh
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"   # then log out/in
docker --version && docker compose version

git clone --branch codex/security-isolation https://github.com/Empire340/personal-ai-assistant.git
cd personal-ai-assistant
git rev-parse --abbrev-ref HEAD   # must print codex/security-isolation
git rev-parse --short HEAD        # record this commit; use it as APP_VERSION
```

If the repo is private, Musk authenticates himself (e.g. `gh auth login`
or a token he enters on the VM); never embed a token in the clone URL or
this document.

## 5. Env file (names only — values entered by Musk on the VM)

```sh
cp .env.example .env
chmod 600 .env
```

Set in `.env` (never commit it; `.gitignore`/`.dockerignore` already
exclude it). Names, grouped:

- Routing/version: `APP_DOMAIN`, `APP_IMAGE`, `APP_VERSION` (= git commit),
  `PORT` (8501 Streamlit; per-service once web/api added)
- Store/provider: `PA_STORE_BACKEND=sqlite`, `PA_PROVIDER`, `PA_MODEL`,
  `PA_DB_PATH` (compose pins `/app/data/personal_ai.db`)
- Keys (only services in use): `OPENROUTER_API_KEY`, `OPENAI_API_KEY`,
  `OPENAI_MODEL`, `FISH_API_KEY`, `FISH_REFERENCE_ID`,
  `SUPABASE_URL`, `SUPABASE_ANON_KEY` (never a service-role key),
  `ADMIN_EMAIL`, `ADMIN_PASSWORD_HASH`
- Web/API (required once gap 1 is fixed): `NEXT_PUBLIC_API_URL`
  (build arg, `https://api.<APP_DOMAIN>`), `PA_CORS_ORIGINS`
  (`https://<APP_DOMAIN>`)
- Image Studio (optional): `PA_IMAGE_ENABLED`, `CLOUDFLARE_ACCOUNT_ID`,
  `CLOUDFLARE_API_TOKEN`, `PA_IMAGE_MODEL`, `PA_IMAGE_EDIT_MODEL`,
  `PA_CUTOUT_MODEL_PATH`, `PA_IMAGE_PER_USER_DAY`, `PA_IMAGE_GLOBAL_DAY`,
  `PA_IMAGE_OWNER_RULES_JSON`
- Tuning (optional, defaults exist): `PA_FAST_MODELS`, `PA_PROVIDER_SORT`,
  `PA_REASONING_EFFORT`, `PA_MAX_TOKENS`, `PA_HISTORY_MESSAGES`,
  `PA_HISTORY_CHARS`, `PA_MEMORY_CHARS`, `PA_REPLY_CACHE_S`,
  `PA_AUTH_CACHE_S`, `PA_MODEL_TIMEOUT_S`, `PA_STREAM_TIMEOUT_S`,
  `PA_FISH_TIMEOUT`, `PA_TAGS_TIMEOUT_S`, `PA_VOICE_CACHE_TTL`,
  `PA_VOICE_CACHE_MAX`

Do not paste `docker compose config` output anywhere shared — it prints
resolved secret values.

## 6. Build, start, health checks

```sh
docker compose build
docker compose up -d
docker compose ps                 # app + caddy (healthy) / running
docker compose logs --tail=100 app caddy
curl -fsS "https://$APP_DOMAIN/_stcore/health"        # Streamlit health via Caddy HTTPS
docker compose exec -T app python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health').status)"
# After gap 1 fix, additionally:
curl -fsS "https://api.$APP_DOMAIN/health"            # FastAPI health
curl -fsSI "https://$APP_DOMAIN/" | head -n 1         # Next.js 200
```

Caddy obtains/renews Let's Encrypt certificates automatically once DNS
points at the VM and 80/443 are open; cert state persists in the
`caddy_data` volume. If issuance fails: `docker compose logs caddy` and
re-check DNS + OCI ingress before retrying (rate limits apply).

## 7. Websocket / streaming checks

- Streamlit needs websockets (`/_stcore/stream`); Caddy `reverse_proxy`
  upgrades automatically. Verify the upgrade is accepted (expect
  `101 Switching Protocols`):

  ```sh
  curl -si -H "Connection: Upgrade" -H "Upgrade: websocket" \
    -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" \
    "https://$APP_DOMAIN/_stcore/stream" | head -n 1
  ```

- The FastAPI service has **no websocket endpoint**; chat/voice use HTTP
  streaming (`POST /chat/stream`, `POST /voice/preview-stream`). After
  gap 1 fix, verify no proxy buffering with a signed-in test account in
  the browser (tokens must arrive incrementally), and check
  `docker compose logs api` during the stream.

## 8. Persistent volume, backup, restore

SQLite lives in the `app_data` named volume at `/app/data`
(`personal_ai.db` + `personal_ai.db.users/*.db`). It survives
`docker compose down` / rebuilds; `docker compose down -v` **deletes**
it — never use `-v` on the VM.

```sh
# Backup (online, integrity-checked; prints the timestamped path)
docker compose exec -T app python scripts/sqlite_backup.py create
mkdir -p ./offhost-backups
docker compose cp "app:/app/data/backups/<timestamp>" ./offhost-backups/
# then copy ./offhost-backups/<timestamp> off the VM to protected,
# encrypted storage (contains user data). Back up .env separately.

# Restore (replaces the DB set; script first snapshots current data)
docker compose cp ./offhost-backups/<timestamp> app:/app/data/backups/
docker compose stop app
docker compose run --rm --no-deps app python scripts/sqlite_backup.py restore \
  /app/data/backups/<timestamp> --confirm-replace
docker compose up -d app
docker compose ps && curl -fsS "https://$APP_DOMAIN/_stcore/health"
```

(If only the api service runs, `scripts/` is not in that image — gap 6;
run the script on the host against a copied volume, or add `scripts/` to
`api/Dockerfile` first.)

## 9. Two-user isolation retest (on the VM, before real users)

```sh
docker compose exec -T app python scripts/phase_b_two_user_isolation.py
# expect: 14/14 checks passed, exit 0
```

Then manually with two staging Supabase accounts in the browser: sign in
as A, save a memory/chat; sign out, sign in as B — B must see none of A's
memory, chat, settings, or permissions; sign back in as A — data intact.
Record date, commit (`APP_VERSION`), and result before go-live.

## 10. Update and rollback

```sh
# Update
docker compose exec -T app python scripts/sqlite_backup.py create   # + copy off-host (§8)
git fetch origin && git checkout codex/security-isolation && git pull --ff-only
# set APP_VERSION=<new commit> in .env, then:
docker compose build && docker compose up -d
docker compose ps && curl -fsS "https://$APP_DOMAIN/_stcore/health"

# Rollback code (previous image tag still on disk)
# set APP_VERSION=<previous commit> in .env, then:
docker compose up -d
docker compose ps && curl -fsS "https://$APP_DOMAIN/_stcore/health"
```

Keep the previous image and the pre-update backup: an app rollback does
not reverse a database schema change — restore data via §8 if needed.
Never merge to `main` or deploy without Musk's approval.

## 11. Status

Static validation only. Blocked on: Oracle account (incident
261229-000444), gap 1 decision (web/api services + Caddy routing), a real
VM + DNS + secrets entered by Musk, then build/health/isolation evidence
from that VM.
