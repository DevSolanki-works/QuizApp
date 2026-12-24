-- Players may write only their own leaderboard row; donations can be submitted
-- but not read or pre-approved. See README.md for when to run this.

begin;

-- Which accounts the signed-in user owns, in leaderboard.google_id form.
-- Reads auth.identities because users can edit their own user_metadata, so an
-- ID taken from the token's user_metadata could be somebody else's.
create schema if not exists private;
revoke all on schema private from public;
grant usage on schema private to anon, authenticated;

create or replace function private.my_player_ids()
returns text[]
language sql
stable
security definer
set search_path = ''
as $$
  select coalesce(array_agg(
    case provider when 'apple' then 'apple:' || provider_id else provider_id end
  ), '{}')
  from auth.identities
  where user_id = (select auth.uid())
    and provider in ('google', 'apple')
$$;
revoke all on function private.my_player_ids() from public;
grant execute on function private.my_player_ids() to anon, authenticated;

-- Replace every existing rule on the two tables, whatever it is called.
do $$
declare p record;
begin
  for p in select tablename, policyname from pg_policies
           where schemaname = 'public' and tablename in ('leaderboard', 'donations')
  loop
    execute format('drop policy %I on public.%I', p.policyname, p.tablename);
  end loop;
end $$;

alter table public.leaderboard enable row level security;
alter table public.donations   enable row level security;

-- Released apps read other players' rows (including google_id) for the rankings.
create policy "Anyone can read the leaderboard"
  on public.leaderboard for select using (true);
create policy "Players add their own row"
  on public.leaderboard for insert to authenticated
  with check (google_id = any ((select private.my_player_ids())::text[]));
create policy "Players update their own row"
  on public.leaderboard for update to authenticated
  using      (google_id = any ((select private.my_player_ids())::text[]))
  with check (google_id = any ((select private.my_player_ids())::text[]));
-- Account deletion in the app relies on this one; without it the row stayed.
create policy "Players delete their own row"
  on public.leaderboard for delete to authenticated
  using (google_id = any ((select private.my_player_ids())::text[]));

-- No read rule: claims hold payment references. The public donor list is the
-- donor_leaderboard view, which runs with its owner's rights on purpose.
alter table public.donations alter column status set default 'pending';
create policy "Anyone can submit a pending donation"
  on public.donations for insert to anon, authenticated
  with check (
    status = 'pending'
    and amount_inr > 0
    and (google_id is null or google_id = any ((select private.my_player_ids())::text[]))
  );

-- A setup helper that nobody needs to call through the API.
do $$
begin
  if to_regprocedure('public.rls_auto_enable()') is not null then
    revoke execute on function public.rls_auto_enable() from public, anon, authenticated;
  end if;
end $$;

commit;
