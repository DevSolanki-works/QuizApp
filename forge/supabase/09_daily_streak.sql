-- Days in a row on the daily challenge. Counted from public.daily_results, so
-- there is nothing new to store and nobody can edit their own.
-- Only the server can use it. 08_daily_challenge.sql must have run.

begin;

-- Days in a row up to p_day. Someone who hasn't played p_day yet keeps the run
-- they had the day before; after a missed day it is 0.
create function public.daily_streak(p_day date, p_google_id text)
returns int
language sql stable
set search_path = ''
as $$
  with runs as (  -- days that follow each other share a last_day
    select day, day + (row_number() over (order by day desc))::int as last_day
    from public.daily_results where google_id = p_google_id and day <= p_day
  )
  select count(*)::int from runs
  where last_day = (select last_day from runs where day >= p_day - 1 order by day desc limit 1);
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

revoke all on function public.daily_streak(date, text), public.daily_save(date, text, int, int)
  from public, anon, authenticated;
grant execute on function public.daily_streak(date, text), public.daily_save(date, text, int, int) to service_role;

commit;
