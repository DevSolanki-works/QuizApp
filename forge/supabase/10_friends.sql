-- Friends, and how they do against each other on the daily challenge.
-- Only the server can use it. Adds new things only; touches nothing that exists.
-- 08_daily_challenge.sql must have run.

begin;

-- What a player gives to people they know so those can ask to be friends.
-- Nobody can look a player up any other way.
create table public.friend_codes (
  google_id text primary key references public.player_wallets on delete cascade,
  code      text not null unique
);

-- One row for each two players who have something between them. 'refused' means
-- `asked` turned `asker` down or removed them: only `asked` can start again.
-- Goes with either player's account.
create table public.friendships (
  id         bigint generated always as identity primary key,
  asker      text not null references public.player_wallets on delete cascade,
  asked      text not null references public.player_wallets on delete cascade,
  status     text not null default 'asked' check (status in ('asked', 'friends', 'refused')),
  created_at timestamptz not null default now(),
  check (asker <> asked)
);
create unique index on public.friendships (least(asker, asked), greatest(asker, asked));
create index on public.friendships (asker);
create index on public.friendships (asked);

alter table public.friend_codes enable row level security;
alter table public.friendships  enable row level security;
revoke all on public.friend_codes, public.friendships from anon, authenticated;
grant select, insert, update, delete on public.friend_codes, public.friendships to service_role;

-- A player's code. p_new is used if they have none yet, or want another one.
-- Null if somebody else has p_new (try a different one) or the account is unknown.
create function public.friend_code(p_google_id text, p_new text, p_replace boolean default false)
returns text
language plpgsql
set search_path = ''
as $$
begin
  perform public.wallet_open(p_google_id);
  begin
    if p_replace then
      update public.friend_codes set code = p_new where google_id = p_google_id;
      if found then return p_new; end if;
    end if;
    insert into public.friend_codes (google_id, code)
    select google_id, p_new from public.player_wallets where google_id = p_google_id
    on conflict (google_id) do nothing;
  exception when unique_violation then
    return null;
  end;
  return (select code from public.friend_codes where google_id = p_google_id);
end;
$$;

-- Ask the player with this code to be friends. Returns what came of it:
-- 'asked', 'friends' (they had asked first, or already were), 'self',
-- 'unknown' (no such code), 'refused' or 'full'.
create function public.friend_ask(p_google_id text, p_code text)
returns text
language plpgsql
set search_path = ''
as $$
declare
  other text := (select google_id from public.friend_codes where code = p_code);
  pair  public.friendships;
begin
  if other is null then return 'unknown'; end if;
  if other = p_google_id then return 'self'; end if;
  perform public.wallet_open(p_google_id);

  select * into pair from public.friendships
  where least(asker, asked) = least(p_google_id, other) and greatest(asker, asked) = greatest(p_google_id, other)
  for update;
  if found and pair.status = 'friends' then return 'friends'; end if;
  if found and pair.status = 'asked' then
    if pair.asker = p_google_id then return 'asked'; end if;
    update public.friendships set status = 'friends' where id = pair.id;
    return 'friends';
  end if;
  if found and pair.asker = p_google_id then return 'refused'; end if;

  if exists (
    select 1 from unnest(array[p_google_id, other]) player
    where (select count(*) from public.friendships
           where player in (asker, asked) and status <> 'refused') >= 100
  ) then
    return 'full';
  end if;
  delete from public.friendships where id = pair.id;  -- they had refused `other`
  insert into public.friendships (asker, asked) values (p_google_id, other)
  on conflict do nothing;  -- both asked at the same moment
  return 'asked';
end;
$$;

-- Accept a request. False if there is none by that number for this player.
create function public.friend_accept(p_google_id text, p_id bigint)
returns boolean
language plpgsql
set search_path = ''
as $$
begin
  update public.friendships set status = 'friends'
  where id = p_id and asked = p_google_id and status = 'asked';
  return found;
end;
$$;

-- Turn down a request, take back your own, or stop being friends.
create function public.friend_remove(p_google_id text, p_id bigint)
returns void
language plpgsql
set search_path = ''
as $$
begin
  delete from public.friendships where id = p_id and asker = p_google_id and status = 'asked';
  update public.friendships
  set status = 'refused',
      asker = case when asker = p_google_id then asked else asker end,
      asked = p_google_id
  where id = p_id and p_google_id in (asker, asked) and status <> 'refused';
end;
$$;

-- The player and their friends with their daily challenge results on p_day and
-- in its week, which starts on Monday, and the requests that wait for an answer.
create function public.friends_board(p_google_id text, p_day date)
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
    select p.*, coalesce(left(l.display_name, 40), 'Player') as name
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
        )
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

revoke all on function public.friend_code(text, text, boolean), public.friend_ask(text, text),
  public.friend_accept(text, bigint), public.friend_remove(text, bigint), public.friends_board(text, date)
  from public, anon, authenticated;
grant execute on function public.friend_code(text, text, boolean), public.friend_ask(text, text),
  public.friend_accept(text, bigint), public.friend_remove(text, bigint), public.friends_board(text, date)
  to service_role;

commit;
