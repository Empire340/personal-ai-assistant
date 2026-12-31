# Owner Control / Admin API contract

Backend for the Next.js Owner Control screens. All routes need
`Authorization: Bearer <Supabase access token>`. Admin = the verified
token's email matches env `ADMIN_EMAIL` (default
`muskbillboard@gmail.com`, case-insensitive). Non-admins get **403** on
every `/admin/*` route; no/invalid token gets 401. Identity never comes
from body/query fields — sending `email`/`user_id`/`is_admin` in a body
does nothing. Errors are `{"detail": "..."}`.

`GET /me` and sign-in/sign-up responses now include `user.is_admin`
(`/me`: top-level `is_admin`) so the frontend can show/hide Owner
Control. Hiding is cosmetic only; the API enforces 403 regardless.

## Status

- `GET /admin/me` and `GET /admin/status` →
  `{id, email, is_admin: true, provider, model, store_backend,
    memory_count, rule_count, rules_version, pending_approvals, config}`

## Teach / train + memories (admin's own store)

- `POST /admin/teach` `{text, kind?="fact"}` → `{status, message, memory}`
  where `status` is `active` | `duplicate`. Uses the existing
  `Assistant.learn()` (dedup/supersede); recalled in admin chats at once.
  `kind` is a short label (`fact`, `knowledge`, `preference`, ...).
- `POST /admin/memories` — alias of teach.
- `GET /admin/memories?status=active|all|forgotten|superseded|pending|rejected`
  (default `active`) → `{memories: [{id, text, kind, status, confidence,
  source, subject, value, conflict_with_id, supersedes_id, created_at,
  updated_at}]}`
- `PATCH /admin/memories/{id}` `{text?, kind?}` → `{memory}` (404 if absent)
- `DELETE /admin/memories/{id}` → soft-forget `{deleted, id, permanent:false,
  status:"forgotten"}`; `?permanent=true` removes the row.

## Owner limits / restrictions (existing PermissionManager)

Rule shape: `{id, action_pattern, effect, enabled, description, priority,
metadata, approval_ttl_seconds}`; `effect` ∈ `allow|deny|require_approval`;
`action_pattern` is a glob like `tool.voice_generate`, `payment.*`.
Responses: `{version, rules, settings}` (+ `rule` where noted). Every
change is a new versioned snapshot.

- `GET /admin/rules`
- `POST /admin/rules` `{action_pattern, effect?="deny", enabled?=true,
  description?, priority?, metadata?, approval_ttl_seconds?}` → 201 + `rule`
- `PATCH /admin/rules/{id}` any subset of the create fields (incl.
  `enabled`) → + `rule`
- `POST /admin/rules/{id}/enable` · `POST /admin/rules/{id}/disable` → + `rule`
- `DELETE /admin/rules/{id}` → + `{deleted: true, id}`
- `PUT /admin/rules/settings` `{approval_ttl_seconds?: int|null,
  require_approval_for_sensitive?: bool}`
- `GET /admin/rules/history` → `{history: [{version, is_current,
  change_note, created_by, created_at, rules, settings}]}`
- `POST /admin/rules/rollback` `{version}`
- `GET /admin/approvals?status=pending|approved|denied|used|expired`
  → `{approvals: [{id, user_id, action, resource, status, requested_by,
  decided_by, reason, created_at, decided_at, expires_at, ttl_seconds}]}`
- `POST /admin/approvals/{id}/approve` · `.../deny` `{reason?}` → `{approval}`

## Personality / intelligence config

Personality/intelligence instructions, temperature and max_tokens keep
their existing stored-config scope. `intelligence.model` is **global
for every user**: `automatic` uses the Gemini → Cloudflare → Groq →
OpenRouter failover chain; a particular catalog value locks every user
to that exact provider/model with no fallback.

Catalog values: `automatic`, `gemini:gemini-3.5-flash-lite`,
`gemini:gemini-3.8-flash`, `cloudflare:@cf/google/gemma-4-26b-a4b-it`,
`groq:openai/gpt-oss-20b`, `openrouter:openrouter/free`. Legacy `""`
normalizes to Automatic and legacy exact Gemini IDs normalize to their
catalog values; anything else → 422.

Global storage is `app_global_settings` in Supabase (migration
`supabase/migrations/202612310003_app_global_settings.sql`: authenticated
SELECT, write only with the verified admin email claim) or a shared
SQLite `global_settings.db`. If the Supabase migration is not applied,
chat fails safe to Automatic and the payload reports
`global_model_migration_required: true`.

- `GET /admin/config` → `{config, models, global_model,
  global_model_locked, global_model_scope: "all_users",
  global_model_migration_required, applied, applied_via}` where
  `models` is Automatic plus configured-provider models only
  (`{value,label,provider,model,configured,hint}`, never secret values)
- `PUT /admin/config` — replace whole config (omitted model → Automatic)
- `PATCH /admin/config` — merge; omitting model leaves global selection

```json
{
  "personality":  {"name": "T-Wise", "tone": "", "style": "",
                   "instructions": ""},
  "intelligence": {"model": "automatic", "temperature": null,
                   "max_tokens": null, "instructions": ""}
}
```

Validation: unknown sections/fields → 422; strings capped (200 chars,
`instructions` 4000); `temperature` null or 0–2; `max_tokens` null or
1–100000.
