-- Additive data-store migration for Personal AI Assistant.
-- Existing rows keep user_id NULL and remain unassigned. RLS hides them from
-- authenticated users; this migration does not claim or delete legacy data.
-- First statement inventories policies on all target tables. Review its result
-- before proceeding. The following guard raises before any DDL if it finds an
-- unknown permissive policy; do not work around that error by dropping a policy.

select schemaname, tablename, policyname, permissive, roles, cmd, qual, with_check
from pg_policies
where schemaname = 'public'
  and tablename in ('memories', 'messages', 'app_learning_events', 'app_settings')
order by tablename, policyname;

do $policy_preflight$
declare
  p record;
  using_expr text;
  check_expr text;
  policy_scope text;
  expected_cmd text;
begin
  for p in
    select tablename, policyname, permissive, roles, cmd, qual, with_check
    from pg_policies
    where schemaname = 'public'
      and tablename in ('memories', 'messages', 'app_learning_events', 'app_settings')
      and permissive = 'PERMISSIVE'
  loop
    using_expr := regexp_replace(lower(coalesce(p.qual, '')), '[[:space:]()]', '', 'g');
    check_expr := regexp_replace(lower(coalesce(p.with_check, '')), '[[:space:]()]', '', 'g');

    -- The old checked-in schema used these two exact policies. They are safe
    -- only with this exact predicate; they are dropped and replaced below.
    if p.tablename = 'memories'
       and p.policyname = 'own memories'
       and p.cmd = 'ALL'
       and p.roles = array['public']::name[]
       and using_expr = 'auth.uid()=user_id'
       and (p.with_check is null or check_expr = 'auth.uid()=user_id') then
      continue;
    end if;
    if p.tablename = 'messages'
       and p.policyname = 'own messages'
       and p.cmd = 'ALL'
       and p.roles = array['public']::name[]
       and using_expr = 'auth.uid()=user_id'
       and (p.with_check is null or check_expr = 'auth.uid()=user_id') then
      continue;
    end if;

    policy_scope := case p.tablename
      when 'app_learning_events' then 'learning'
      when 'app_settings' then 'settings'
      else p.tablename
    end;
    expected_cmd := case
      when p.policyname = format('personal_ai_%s_select_own', policy_scope) then 'SELECT'
      when p.policyname = format('personal_ai_%s_insert_own', policy_scope) then 'INSERT'
      when p.policyname = format('personal_ai_%s_update_own', policy_scope) then 'UPDATE'
      when p.policyname = format('personal_ai_%s_delete_own', policy_scope) then 'DELETE'
      else null
    end;

    if expected_cmd is not null
       and p.cmd = expected_cmd
       and p.roles = array['authenticated']::name[]
       and (
         (expected_cmd = 'SELECT' and using_expr in ('auth.uid()=user_id', 'selectauth.uid()=user_id', 'selectauth.uid()asuid=user_id') and p.with_check is null)
         or (expected_cmd = 'INSERT' and p.qual is null and check_expr in ('auth.uid()=user_id', 'selectauth.uid()=user_id', 'selectauth.uid()asuid=user_id'))
         or (expected_cmd = 'UPDATE'
             and using_expr in ('auth.uid()=user_id', 'selectauth.uid()=user_id', 'selectauth.uid()asuid=user_id')
             and check_expr in ('auth.uid()=user_id', 'selectauth.uid()=user_id', 'selectauth.uid()asuid=user_id'))
         or (expected_cmd = 'DELETE' and using_expr in ('auth.uid()=user_id', 'selectauth.uid()=user_id', 'selectauth.uid()asuid=user_id') and p.with_check is null)
       ) then
      continue;
    end if;

    raise exception
      'Unknown or unsafe permissive RLS policy "%" on public.%. Migration blocked before schema changes; inspect pg_policies and explicitly review it.',
      p.policyname, p.tablename;
  end loop;
end
$policy_preflight$;

alter table public.memories
  add column if not exists user_id uuid references auth.users(id) on delete cascade,
  add column if not exists kind text not null default 'fact',
  add column if not exists confidence double precision not null default 0.8,
  add column if not exists source text not null default 'owner',
  add column if not exists subject text,
  add column if not exists value text,
  add column if not exists conflict_with_id bigint references public.memories(id) on delete set null,
  add column if not exists supersedes_id bigint references public.memories(id) on delete set null,
  add column if not exists updated_at timestamptz;

update public.memories set updated_at = created_at where updated_at is null;
alter table public.memories alter column updated_at set default now();
alter table public.memories alter column updated_at set not null;
create index if not exists memories_user_id_id_idx on public.memories(user_id, id);
create index if not exists memories_user_status_idx on public.memories(user_id, status);
create index if not exists memories_user_subject_idx on public.memories(user_id, subject);

alter table public.messages
  add column if not exists user_id uuid references auth.users(id) on delete cascade;
create index if not exists messages_user_id_id_idx on public.messages(user_id, id);

create table if not exists public.app_learning_events (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  event text not null,
  memory_id bigint,
  detail text not null default '',
  created_at timestamptz not null default now()
);
create index if not exists app_learning_events_user_id_id_idx
  on public.app_learning_events(user_id, id desc);

create table if not exists public.app_settings (
  user_id uuid not null references auth.users(id) on delete cascade,
  key text not null,
  value text not null,
  primary key (user_id, key)
);

alter table public.memories enable row level security;
alter table public.messages enable row level security;
alter table public.app_learning_events enable row level security;
alter table public.app_settings enable row level security;

revoke all on public.memories, public.messages,
  public.app_learning_events, public.app_settings from anon;
grant select, insert, update, delete on public.memories, public.messages,
  public.app_learning_events, public.app_settings to authenticated;
grant usage, select on sequence public.memories_id_seq,
  public.messages_id_seq,
  public.app_learning_events_id_seq to authenticated;

-- Remove the two exact, audited legacy policies allowed by the preflight.
drop policy if exists "own memories" on public.memories;
drop policy if exists "own messages" on public.messages;

drop policy if exists personal_ai_memories_select_own on public.memories;
drop policy if exists personal_ai_memories_insert_own on public.memories;
drop policy if exists personal_ai_memories_update_own on public.memories;
drop policy if exists personal_ai_memories_delete_own on public.memories;
create policy personal_ai_memories_select_own on public.memories
  for select to authenticated using ((select auth.uid()) = user_id);
create policy personal_ai_memories_insert_own on public.memories
  for insert to authenticated with check ((select auth.uid()) = user_id);
create policy personal_ai_memories_update_own on public.memories
  for update to authenticated using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
create policy personal_ai_memories_delete_own on public.memories
  for delete to authenticated using ((select auth.uid()) = user_id);

drop policy if exists personal_ai_messages_select_own on public.messages;
drop policy if exists personal_ai_messages_insert_own on public.messages;
drop policy if exists personal_ai_messages_update_own on public.messages;
drop policy if exists personal_ai_messages_delete_own on public.messages;
create policy personal_ai_messages_select_own on public.messages
  for select to authenticated using ((select auth.uid()) = user_id);
create policy personal_ai_messages_insert_own on public.messages
  for insert to authenticated with check ((select auth.uid()) = user_id);
create policy personal_ai_messages_update_own on public.messages
  for update to authenticated using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
create policy personal_ai_messages_delete_own on public.messages
  for delete to authenticated using ((select auth.uid()) = user_id);

drop policy if exists personal_ai_learning_select_own on public.app_learning_events;
drop policy if exists personal_ai_learning_insert_own on public.app_learning_events;
drop policy if exists personal_ai_learning_update_own on public.app_learning_events;
drop policy if exists personal_ai_learning_delete_own on public.app_learning_events;
create policy personal_ai_learning_select_own on public.app_learning_events
  for select to authenticated using ((select auth.uid()) = user_id);
create policy personal_ai_learning_insert_own on public.app_learning_events
  for insert to authenticated with check ((select auth.uid()) = user_id);
create policy personal_ai_learning_update_own on public.app_learning_events
  for update to authenticated using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
create policy personal_ai_learning_delete_own on public.app_learning_events
  for delete to authenticated using ((select auth.uid()) = user_id);

drop policy if exists personal_ai_settings_select_own on public.app_settings;
drop policy if exists personal_ai_settings_insert_own on public.app_settings;
drop policy if exists personal_ai_settings_update_own on public.app_settings;
drop policy if exists personal_ai_settings_delete_own on public.app_settings;
create policy personal_ai_settings_select_own on public.app_settings
  for select to authenticated using ((select auth.uid()) = user_id);
create policy personal_ai_settings_insert_own on public.app_settings
  for insert to authenticated with check ((select auth.uid()) = user_id);
create policy personal_ai_settings_update_own on public.app_settings
  for update to authenticated using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);
create policy personal_ai_settings_delete_own on public.app_settings
  for delete to authenticated using ((select auth.uid()) = user_id);
