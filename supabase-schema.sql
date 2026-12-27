-- Empire's Personal AI persistent DB (Supabase free)
create table if not exists profiles(id uuid primary key references auth.users, email text, role text default 'user', disabled boolean default false, created_at timestamptz default now());
create table if not exists memories(id bigint generated always as identity primary key, user_id uuid references auth.users, text text, status text default 'active', created_at timestamptz default now());
create table if not exists messages(id bigint generated always as identity primary key, user_id uuid references auth.users, role text, content text, created_at timestamptz default now());
create table if not exists voice_history(id bigint generated always as identity primary key, user_id uuid references auth.users, text text, tagged_text text, voice_id text, created_at timestamptz default now());
alter table profiles enable row level security; alter table memories enable row level security; alter table messages enable row level security; alter table voice_history enable row level security;
create policy "own profiles" on profiles for all using (auth.uid()=id);
create policy "own memories" on memories for all using (auth.uid()=user_id);
create policy "own messages" on messages for all using (auth.uid()=user_id);
create policy "own voice" on voice_history for all using (auth.uid()=user_id);
