-- The daily challenge: the ten questions of each day, and how players did.
-- Only the server can use it. Adds new things only; touches nothing that exists.

begin;

-- Kept rather than worked out again, so a new server version can't change the
-- questions halfway through a day.
create table public.daily_challenges (
  day       date primary key,   -- in India time, see backend/app/services/daily.py
  questions jsonb not null
);

-- One row per player per day: a player's first result is the one that counts.
-- Goes with the player's account.
create table public.daily_results (
  day         date not null,
  google_id   text not null references public.player_wallets on delete cascade,
  score       int  not null check (score >= 0),
  correct     int  not null check (correct between 0 and 10),
  finished_at timestamptz not null default now(),
  primary key (day, google_id)
);
create index on public.daily_results (google_id);

alter table public.daily_challenges enable row level security;
alter table public.daily_results    enable row level security;
revoke all on public.daily_challenges, public.daily_results from anon, authenticated;
grant select, insert, update, delete on public.daily_challenges, public.daily_results to service_role;

-- The questions of a day, or null, and what was asked in the 60 days before it.
create function public.daily_questions(p_day date)
returns jsonb
language sql stable
set search_path = ''
as $$
  select jsonb_build_object(
    'questions', (select questions from public.daily_challenges where day = p_day),
    'recent', (
      select coalesce(jsonb_agg(q ->> 'question'), '[]'::jsonb)
      from public.daily_challenges c cross join jsonb_array_elements(c.questions) q
      where c.day < p_day and c.day >= p_day - 60
    )
  );
$$;

-- Set the questions of a day, unless it has some already. Returns the day's questions.
create function public.daily_open(p_day date, p_questions jsonb)
returns jsonb
language plpgsql
set search_path = ''
as $$
begin
  insert into public.daily_challenges (day, questions) values (p_day, p_questions)
  on conflict (day) do nothing;
  return (select questions from public.daily_challenges where day = p_day);
end;
$$;

-- Save a player's result. False if they already have one for that day.
create function public.daily_finish(p_day date, p_google_id text, p_score int, p_correct int)
returns boolean
language plpgsql
set search_path = ''
as $$
begin
  perform public.wallet_open(p_google_id);
  insert into public.daily_results (day, google_id, score, correct)
  select p_day, w.google_id, p_score, p_correct
  from public.player_wallets w where w.google_id = p_google_id
  on conflict (day, google_id) do nothing;
  return found;
end;
$$;

-- How a day stands: number of players, the top ten, and one player's own place.
create function public.daily_standing(p_day date, p_google_id text default null)
returns jsonb
language sql stable
set search_path = ''
as $$
  with ranked as (
    select r.google_id, r.score, r.correct, r.finished_at, l.display_name,
           rank() over (order by r.score desc) as place
    from public.daily_results r left join public.leaderboard l using (google_id)
    where r.day = p_day
  )
  select jsonb_build_object(
    'players', (select count(*) from ranked),
    'top', (
      select coalesce(jsonb_agg(jsonb_build_object(
        'rank', place, 'name', coalesce(display_name, 'Player'), 'score', score, 'correct', correct,
        'you', google_id is not distinct from p_google_id
      ) order by place, finished_at), '[]'::jsonb)
      from (select * from ranked order by place, finished_at limit 10) best
    ),
    'mine', (
      select jsonb_build_object('rank', place, 'score', score, 'correct', correct)
      from ranked where google_id = p_google_id
    )
  );
$$;

revoke all on function public.daily_questions(date), public.daily_open(date, jsonb),
  public.daily_finish(date, text, int, int), public.daily_standing(date, text) from public, anon, authenticated;
grant execute on function public.daily_questions(date), public.daily_open(date, jsonb),
  public.daily_finish(date, text, int, int), public.daily_standing(date, text) to service_role;

commit;
