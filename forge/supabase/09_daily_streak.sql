-- Days in a row on the daily challenge. Counted from public.daily_results, so
-- nobody can edit their own. A player who missed one day can get their run back.
-- Only the server can use it. 08_daily_challenge.sql must have run.

begin;

-- The missed days that players got back by watching an ad. They keep a run
-- together but don't add to it. Goes with the player's account.
create table public.daily_rescues (
  day       date not null,
  google_id text not null references public.player_wallets on delete cascade,
  primary key (day, google_id)
);
create index on public.daily_rescues (google_id);
alter table public.daily_rescues enable row level security;
revoke all on public.daily_rescues from anon, authenticated;
grant select, insert, update, delete on public.daily_rescues to service_role;

-- Days in a row up to p_day. Someone who hasn't played p_day yet keeps the run
-- they had the day before; after a missed day it is 0.
create function public.daily_streak(p_day date, p_google_id text)
returns int
language sql stable
set search_path = ''
as $$
  with days as (
    select day, 1 as played from public.daily_results where google_id = p_google_id and day <= p_day
    union all
    select day, 0 from public.daily_rescues where google_id = p_google_id and day <= p_day
  ), runs as (  -- days that follow each other share a last_day
    select day, played, day + (row_number() over (order by day desc))::int as last_day from days
  )
  select coalesce(sum(played), 0)::int from runs
  where last_day = (select last_day from runs where day >= p_day - 1 order by day desc limit 1);
$$;

-- The run a player can still get back on p_day: they played two days before,
-- missed the day before, and haven't played p_day yet. Otherwise 0.
create function public.daily_lost_streak(p_day date, p_google_id text)
returns int
language sql stable
set search_path = ''
as $$
  select case
    when exists (select 1 from public.daily_results where google_id = p_google_id and day = p_day - 2)
      and not exists (select 1 from public.daily_results where google_id = p_google_id and day in (p_day - 1, p_day))
      and not exists (select 1 from public.daily_rescues where google_id = p_google_id and day = p_day - 1)
    then public.daily_streak(p_day - 2, p_google_id) else 0 end;
$$;

-- Get that run back. False if there is none.
create function public.daily_rescue(p_day date, p_google_id text)
returns boolean
language plpgsql
set search_path = ''
as $$
begin
  if public.daily_lost_streak(p_day, p_google_id) = 0 then
    return false;
  end if;
  insert into public.daily_rescues (day, google_id) values (p_day - 1, p_google_id)
  on conflict (day, google_id) do nothing;
  return true;
end;
$$;

-- Save a player's result, as daily_finish does. Returns their days in a row
-- with this one, or null if they already have a result for that day.
create function public.daily_save(p_day date, p_google_id text, p_score int, p_correct int)
returns int
language plpgsql
set search_path = ''
as $$
begin
  if not public.daily_finish(p_day, p_google_id, p_score, p_correct) then
    return null;
  end if;
  return public.daily_streak(p_day, p_google_id);
end;
$$;

-- App versions up to 1.8.0 (iPhone 1.1.5) keep an older streak, for any game,
-- in public.leaderboard, and only correct it when its owner plays again. Set
-- the ones that ended to 0. Dates are the phone's, up to a day behind UTC, and
-- a run still counts the day after its last game.
create function public.clear_ended_streaks()
returns int
language plpgsql
set search_path = ''
as $$
declare
  cleared int;
begin
  update public.leaderboard set daily_streak = 0
  where daily_streak > 0
    and coalesce(last_played_date::text, '') < ((now() at time zone 'utc')::date - 2)::text;
  get diagnostics cleared = row_count;
  return cleared;
end;
$$;

revoke all on function public.daily_streak(date, text), public.daily_lost_streak(date, text),
  public.daily_rescue(date, text), public.daily_save(date, text, int, int), public.clear_ended_streaks()
  from public, anon, authenticated;
grant execute on function public.daily_streak(date, text), public.daily_lost_streak(date, text),
  public.daily_rescue(date, text), public.daily_save(date, text, int, int), public.clear_ended_streaks()
  to service_role;

commit;
