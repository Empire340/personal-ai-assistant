-- Empire Personal AI: Supabase schema
-- Run as the project owner in the Supabase SQL editor.
-- Never put a service-role key in the website or mobile app.

create extension if not exists pgcrypto;

create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  display_name text not null default '',
  role text not null default 'customer' check (role in ('customer', 'admin')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.memories (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  memory_key text not null,
  memory_value jsonb not null,
  source text not null default 'user',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique(user_id, memory_key)
);

create table if not exists public.messages (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  conversation_id uuid not null,
  role text not null check (role in ('user', 'assistant', 'system')),
  content text not null,
  model text,
  created_at timestamptz not null default now()
);

create table if not exists public.voice_notes (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  title text not null default 'Voice note',
  text_content text not null,
  emotion_tag text not null,
  fish_audio_file_id text,
  storage_path text,
  duration_seconds numeric(8,2),
  format text,
  created_at timestamptz not null default now()
);

create table if not exists public.usage_events (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references auth.users(id) on delete set null,
  event_type text not null,
  units numeric(12,3) not null default 1,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index if not exists messages_user_created_idx on public.messages(user_id, created_at desc);
create index if not exists messages_conversation_idx on public.messages(user_id, conversation_id, created_at);
create index if not exists memories_user_idx on public.memories(user_id);
create index if not exists voice_notes_user_created_idx on public.voice_notes(user_id, created_at desc);
create index if not exists usage_events_user_created_idx on public.usage_events(user_id, created_at desc);

-- Role assignment is deliberately not exposed through customer RLS policies.
-- Set the owner's profile role to admin from the trusted Supabase SQL editor.
create or replace function public.is_empire_admin()
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1 from public.profiles p
    where p.id = auth.uid() and p.role = 'admin'
  );
$$;

alter table public.profiles enable row level security;
alter table public.memories enable row level security;
alter table public.messages enable row level security;
alter table public.voice_notes enable row level security;
alter table public.usage_events enable row level security;

create policy "profiles_select_self_or_admin" on public.profiles
  for select to authenticated using (id = auth.uid() or public.is_empire_admin());
create policy "profiles_update_self_or_admin" on public.profiles
  for update to authenticated using (id = auth.uid() or public.is_empire_admin())
  with check (id = auth.uid() or public.is_empire_admin());
-- Customers cannot insert profiles with an admin role. Provision profiles with a trusted trigger/server.
create policy "profiles_insert_customer_self" on public.profiles
  for insert to authenticated with check (id = auth.uid() and role = 'customer');

create policy "memories_owner_or_admin" on public.memories
  for all to authenticated using (user_id = auth.uid() or public.is_empire_admin())
  with check (user_id = auth.uid() or public.is_empire_admin());
create policy "messages_owner_or_admin" on public.messages
  for all to authenticated using (user_id = auth.uid() or public.is_empire_admin())
  with check (user_id = auth.uid() or public.is_empire_admin());
create policy "voice_notes_owner_or_admin" on public.voice_notes
  for all to authenticated using (user_id = auth.uid() or public.is_empire_admin())
  with check (user_id = auth.uid() or public.is_empire_admin());
create policy "usage_events_owner_or_admin" on public.usage_events
  for select to authenticated using (user_id = auth.uid() or public.is_empire_admin());
create policy "usage_events_service_insert" on public.usage_events
  for insert to service_role with check (true);

grant select, insert on public.profiles to authenticated;
grant update (display_name, updated_at) on public.profiles to authenticated;
grant select, insert, update, delete on public.memories to authenticated;
grant select, insert, update, delete on public.messages to authenticated;
grant select, insert, update, delete on public.voice_notes to authenticated;
grant select on public.usage_events to authenticated;

