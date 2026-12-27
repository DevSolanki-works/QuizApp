-- The parts of Supabase and of the live schema that the rules depend on.
create role anon; create role authenticated; create role service_role bypassrls;
create schema auth;
grant usage on schema auth, public to anon, authenticated, service_role;
create function auth.uid() returns uuid language sql stable as
  $$ select (nullif(current_setting('request.jwt.claims', true), '')::json->>'sub')::uuid $$;
create table auth.identities (user_id uuid, provider text, provider_id text);
insert into auth.identities values
  ('00000000-0000-0000-0000-00000000000a', 'google', 'ana'),
  ('00000000-0000-0000-0000-00000000000b', 'google', 'ben'),
  ('00000000-0000-0000-0000-00000000000c', 'apple',  'cat'),
  ('00000000-0000-0000-0000-00000000000d', 'email',  'ana');

alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
create table public.leaderboard (
  google_id text primary key, display_name text, coins numeric, trophies int, updated_at timestamptz default now(),
  tickets_today int default 3, ad_tickets_used_today int default 0, last_ticket_date text default '',
  last_reward_date text default '', reward_day int default 0, reward_cycle_completed boolean default false,
  daily_streak int default 0, last_played_date date);
create table public.donations (
  id bigint generated always as identity primary key, display_name text, google_id text,
  amount_inr numeric, upi_txn_id text unique, status text default 'pending');
create table public.push_tokens (user_id text primary key, fcm_token text);
create view public.donor_leaderboard as
  select display_name, sum(amount_inr) as total_donated from public.donations where status = 'approved' group by 1;
create function public.rls_auto_enable() returns void language sql as 'select';

alter table public.leaderboard enable row level security;
alter table public.donations   enable row level security;
alter table public.push_tokens enable row level security;
create policy a on public.leaderboard for select using (true);
create policy b on public.leaderboard for insert with check (true);
create policy c on public.leaderboard for update using (true);
create policy d on public.donations for insert with check (true);
create policy e on public.donations for select using (true);
create policy f on public.push_tokens for all using (true);

insert into public.leaderboard values ('ana','Ana',500,60), ('ben','Ben',300,50), ('apple:cat','Cat',100,50);
insert into public.donations (display_name, amount_inr, upi_txn_id, status) values ('Ana', 100, 'txn-0', 'approved');
insert into public.push_tokens values ('ana', 'token-a');

-- Run `stmt` as a role and compare the rows it touched, or 'denied', with `want`.
-- The statement is always undone, so checks don't affect each other.
create function public.expect(what text, who text, sub text, stmt text, want text) returns void
language plpgsql as $f$
declare got text; n int;
begin
  begin
    perform set_config('request.jwt.claims',
      case when sub is null then '' else json_build_object('sub', '00000000-0000-0000-0000-00000000000' || sub)::text end, true);
    execute format('set local role %I', who);
    execute stmt;
    get diagnostics n = row_count;
    raise exception using errcode = 'P0099', message = n::text;
  exception
    when sqlstate 'P0099' then got := sqlerrm;
    when insufficient_privilege then got := 'denied';
  end;
  if got is distinct from want then
    raise exception 'FAILED: % (wanted %, got %)', what, want, got;
  end if;
end $f$;
