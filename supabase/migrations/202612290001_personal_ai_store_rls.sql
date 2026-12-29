-- Additive data-store migration for Personal AI Assistant.
-- Existing rows keep user_id NULL and remain unassigned. RLS hides them from
-- authenticated users; this migration does not claim or delete legacy data.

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
