-- Durable permissions runtime (PA_STORE_BACKEND=supabase): owner rules,
-- approvals and audit in Supabase Postgres behind RLS.
-- Stage 3: Restrictions & Permissions Foundation (Supabase/Postgres)
-- Additive only; does not alter existing app tables. Idempotent: safe to
-- re-run. DO NOT apply to production until Musk approves deployment;
-- test in a staging Supabase project first.
--
-- Security review notes (2026-12-28):
-- * RLS enabled AND forced on every table; anon/public get no access.
-- * Owner isolation: every policy requires auth.uid() = user_id, and
--   created_by / requested_by / decided_by / actor cannot be spoofed
--   (must equal auth.uid() when set).
-- * No DELETE for authenticated users anywhere: config history, approvals
--   and the audit log cannot be erased through the API.
-- * restriction_configs: SELECT + INSERT + UPDATE(is_current) only, so
--   past versions cannot be rewritten.
-- * approval_requests: SELECT + INSERT(pending only) +
--   UPDATE(status, decided_by, decided_at, reason, expires_at) only, with
--   checks that a decided row names the decider. Expiry/single-use are
--   enforced by the app's atomic UPDATE ... WHERE status='approved'
--   AND expires_at > now(); direct API updates remain owner-only.
-- * permission_audit_log: SELECT + INSERT only (append-only).
-- * service_role bypasses RLS by design (Supabase): keep that key server-
--   side only, never in the web/mobile client. The app must pass user_id
--   from the authenticated session, never from client input.
create extension if not exists pgcrypto;

create table if not exists restriction_configs(
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users on delete cascade,
  version int not null check (version > 0),
  is_current boolean not null default false,
  config_json jsonb not null check (jsonb_typeof(config_json) = 'object'),
  change_note text not null default '',
  created_by uuid not null,
  created_at timestamptz not null default now(),
  unique(user_id, version)
);
create table if not exists approval_requests(
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users on delete cascade,
  action text not null check (length(btrim(action)) > 0),
  resource text,
  status text not null default 'pending'
    check (status in ('pending','approved','denied','used','expired')),
  requested_by uuid not null,
  decided_by uuid,
  reason text not null default '',
  created_at timestamptz not null default now(),
  decided_at timestamptz,
  expires_at timestamptz,
  ttl_seconds int check (ttl_seconds is null or ttl_seconds > 0),
  check (status = 'pending' or decided_by is not null or status = 'expired')
);
create table if not exists permission_audit_log(
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users on delete cascade,
  actor uuid not null,
  event_type text not null,
  action text not null default '',
  decision text not null default '',
  detail_json jsonb not null default '{}' check (jsonb_typeof(detail_json) = 'object'),
  created_at timestamptz not null default now()
);

-- Upgrade path if an earlier Stage 3 draft was applied in staging.
alter table approval_requests add column if not exists expires_at timestamptz;
alter table approval_requests add column if not exists ttl_seconds int;
alter table approval_requests drop constraint if exists approval_requests_status_check;
alter table approval_requests add constraint approval_requests_status_check
  check (status in ('pending','approved','denied','used','expired'));

alter table restriction_configs enable row level security;
alter table restriction_configs force row level security;
alter table approval_requests enable row level security;
alter table approval_requests force row level security;
alter table permission_audit_log enable row level security;
alter table permission_audit_log force row level security;

revoke all on restriction_configs, approval_requests, permission_audit_log
  from public, anon;
revoke all on restriction_configs, approval_requests, permission_audit_log
  from authenticated;
grant select, insert on restriction_configs to authenticated;
grant update (is_current) on restriction_configs to authenticated;
grant select, insert on approval_requests to authenticated;
grant update (status, decided_by, decided_at, reason, expires_at)
  on approval_requests to authenticated;
grant select, insert on permission_audit_log to authenticated;

drop policy if exists "own restriction configs" on restriction_configs;
drop policy if exists "own configs select" on restriction_configs;
drop policy if exists "own configs insert" on restriction_configs;
drop policy if exists "own configs update current" on restriction_configs;
create policy "own configs select" on restriction_configs
  for select to authenticated using (auth.uid() = user_id);
create policy "own configs insert" on restriction_configs
  for insert to authenticated with check (auth.uid() = user_id and created_by = auth.uid());
create policy "own configs update current" on restriction_configs
  for update to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id);

drop policy if exists "own approval requests" on approval_requests;
drop policy if exists "own approvals select" on approval_requests;
drop policy if exists "own approvals insert" on approval_requests;
drop policy if exists "own approvals update" on approval_requests;
create policy "own approvals select" on approval_requests
  for select to authenticated using (auth.uid() = user_id);
create policy "own approvals insert" on approval_requests
  for insert to authenticated with check (
    auth.uid() = user_id and requested_by = auth.uid()
    and status = 'pending' and decided_by is null and decided_at is null);
create policy "own approvals update" on approval_requests
  for update to authenticated using (auth.uid() = user_id)
  with check (
    auth.uid() = user_id
    and (decided_by is null or decided_by = auth.uid()));

drop policy if exists "own audit read" on permission_audit_log;
drop policy if exists "own audit insert" on permission_audit_log;
create policy "own audit read" on permission_audit_log
  for select to authenticated using (auth.uid() = user_id);
create policy "own audit insert" on permission_audit_log
  for insert to authenticated with check (auth.uid() = user_id and actor = auth.uid());

create index if not exists idx_restriction_configs_user
  on restriction_configs(user_id, version);
create unique index if not exists idx_restriction_configs_one_current
  on restriction_configs(user_id) where is_current;
create index if not exists idx_approval_requests_user
  on approval_requests(user_id, status);
create index if not exists idx_approval_requests_expiry
  on approval_requests(status, expires_at);
create index if not exists idx_permission_audit_user
  on permission_audit_log(user_id, id);

-- Identity sequences: inserts need sequence usage on some setups.
grant usage, select on sequence restriction_configs_id_seq,
  permission_audit_log_id_seq to authenticated;
