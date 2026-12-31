-- Global admin model selection for Musk AI.
-- Automatic = every user gets the failover chain. A particular
-- provider:model value = every user locked to that exact model.
-- Backend reads with each authenticated user's JWT and writes only
-- with the verified admin's JWT. NOT applied by this file alone.

create table if not exists public.app_global_settings (
  key text primary key,
  value text not null,
  updated_by uuid references auth.users(id) on delete set null,
  updated_at timestamptz not null default now(),
  constraint app_global_settings_model_selection_check check (
    key <> 'model_selection' or value in (
      'automatic',
      'gemini:gemini-3.5-flash-lite',
      'gemini:gemini-3.8-flash',
      'cloudflare:@cf/google/gemma-4-26b-a4b-it',
      'groq:openai/gpt-oss-20b',
      'openrouter:openrouter/free'
    )
  )
);

insert into public.app_global_settings (key, value)
values ('model_selection', 'automatic')
on conflict (key) do nothing;

alter table public.app_global_settings enable row level security;
alter table public.app_global_settings force row level security;

revoke all on public.app_global_settings from anon;
revoke all on public.app_global_settings from authenticated;
grant select, insert, update on public.app_global_settings to authenticated;

drop policy if exists app_global_settings_select_authenticated
  on public.app_global_settings;
drop policy if exists app_global_settings_insert_admin
  on public.app_global_settings;
drop policy if exists app_global_settings_update_admin
  on public.app_global_settings;

create policy app_global_settings_select_authenticated
  on public.app_global_settings
  for select to authenticated
  using (true);

create policy app_global_settings_insert_admin
  on public.app_global_settings
  for insert to authenticated
  with check (
    lower(coalesce(auth.jwt() ->> 'email', '')) = 'muskbillboard@gmail.com'
    and (select auth.uid()) = updated_by
  );

create policy app_global_settings_update_admin
  on public.app_global_settings
  for update to authenticated
  using (
    lower(coalesce(auth.jwt() ->> 'email', '')) = 'muskbillboard@gmail.com'
  )
  with check (
    lower(coalesce(auth.jwt() ->> 'email', '')) = 'muskbillboard@gmail.com'
    and (select auth.uid()) = updated_by
  );

notify pgrst, 'reload schema';
