-- Daily challenge ranks for everyone, and more to compare between friends.
-- Only the server can use it. 10_friends.sql must have run.

begin;

-- The best 50 on the daily challenge, and one player's own place. p_by is
-- 'today' (score on p_day), 'week' (score since its Monday) or 'streak' (days
-- in a row).
create function public.daily_ranks(p_day date, p_by text, p_google_id text default null)
returns jsonb
language sql stable
set search_path = ''
as $$
  with found as (
    select google_id, score::bigint as value, correct::bigint as detail
    from public.daily_results where p_by = 'today' and day = p_day
    union all
    select google_id, sum(score), count(*)
    from public.daily_results
    where p_by = 'week' and day between date_trunc('week', p_day)::date and p_day group by google_id
    union all
    select google_id, public.daily_streak(p_day, google_id), null
    from public.daily_results  -- p_day - 2 for those who got the day before back
    where p_by = 'streak' and day between p_day - 2 and p_day group by google_id
  ), ranked as (
    select f.*, coalesce(left(l.display_name, 40), 'Player') as name, rank() over (order by f.value desc) as place
    from found f left join public.leaderboard l using (google_id)
    where p_by <> 'streak' or f.value > 0
  )
  select jsonb_build_object(
    'top', (
      select coalesce(jsonb_agg(jsonb_build_object(
        'place', place, 'name', name, 'value', value, 'detail', detail, 'you', google_id is not distinct from p_google_id
      ) order by place, name), '[]'::jsonb)
      from (select * from ranked order by place, name limit 50) best
    ),
    'mine', (
      select jsonb_build_object('place', place, 'value', value, 'detail', detail)
      from ranked where google_id = p_google_id
    )
  );
$$;

-- As in 10_friends.sql, plus each friend's days in a row, coins and trophies.
create or replace function public.friends_board(p_google_id text, p_day date)
returns jsonb
language sql stable
set search_path = ''
as $$
  with pairs as (
    select f.id, f.status, f.asker = p_google_id as mine,
           case when f.asker = p_google_id then f.asked else f.asker end as google_id
    from public.friendships f
    where p_google_id in (f.asker, f.asked) and f.status <> 'refused'
  ), people as (
    select null::bigint as id, 'you' as status, true as mine, p_google_id as google_id
    union all
    select id, status, mine, google_id from pairs
  ), named as (
    select p.*, coalesce(left(l.display_name, 40), 'Player') as name,
           coalesce(l.coins, 0) as coins, coalesce(l.trophies, 0) as trophies
    from people p left join public.leaderboard l using (google_id)
  )
  select jsonb_build_object(
    'players', (
      select jsonb_agg(jsonb_build_object(
        'id', n.id, 'name', n.name, 'you', n.status = 'you',
        'today', (
          select jsonb_build_object('score', r.score, 'correct', r.correct)
          from public.daily_results r where r.google_id = n.google_id and r.day = p_day
        ),
        'week', (
          select jsonb_build_object('score', coalesce(sum(r.score), 0), 'days', count(*))
          from public.daily_results r
          where r.google_id = n.google_id and r.day between date_trunc('week', p_day)::date and p_day
        ),
        'streak', public.daily_streak(p_day, n.google_id), 'coins', n.coins, 'trophies', n.trophies
      ) order by n.name, n.id)
      from named n where n.status in ('you', 'friends')
    ),
    'requests', (
      select coalesce(jsonb_agg(jsonb_build_object('id', id, 'name', name) order by id), '[]'::jsonb)
      from named where status = 'asked' and not mine
    ),
    'sent', (
      select coalesce(jsonb_agg(jsonb_build_object('id', id, 'name', name) order by id), '[]'::jsonb)
      from named where status = 'asked' and mine
    )
  );
$$;

revoke all on function public.daily_ranks(date, text, text) from public, anon, authenticated;
grant execute on function public.daily_ranks(date, text, text) to service_role;

commit;
