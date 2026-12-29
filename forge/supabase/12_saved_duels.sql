-- Finished duels, kept so that someone who finds nobody waiting can play
-- against a real player's earlier game. Only the server can use them.
-- Adds new things only; touches nothing that exists.

begin;

-- One player's side of one duel. `deck` names its ten questions: whoever has
-- played a deck has a row with it, and never meets it again.
-- Goes with the player's account.
create table public.saved_duels (
  id         bigint generated always as identity primary key,
  google_id  text not null references public.player_wallets on delete cascade,
  deck       uuid not null,
  topic      text not null,
  questions  jsonb not null,   -- ids, see question_id() in backend/app/services/quick_picks.py
  answers    jsonb not null,   -- per question: [option or null, milliseconds, points]
  correct    int not null check (correct between 0 and 10),
  playable   boolean not null, -- false for a game too poor to play against
  created_at timestamptz not null default now()
);
create index on public.saved_duels (google_id, created_at desc);
create index on public.saved_duels (created_at desc);

alter table public.saved_duels enable row level security;
revoke all on public.saved_duels from anon, authenticated;
grant select, insert, update, delete on public.saved_duels to service_role;

-- Keep a finished duel: the newest 20 of each player, for up to 180 days.
create function public.duel_save(
  p_google_id text, p_deck uuid, p_topic text, p_questions jsonb, p_answers jsonb, p_correct int, p_playable boolean
)
returns void
language plpgsql
set search_path = ''
as $$
begin
  insert into public.saved_duels (google_id, deck, topic, questions, answers, correct, playable)
  select google_id, p_deck, p_topic, p_questions, p_answers, p_correct, p_playable
  from public.player_wallets where google_id = p_google_id;
  delete from public.saved_duels where id in (
    select id from public.saved_duels where google_id = p_google_id order by created_at desc, id desc offset 20
  );
  delete from public.saved_duels where created_at < now() - interval '180 days';
end;
$$;

-- Up to five games this player could play against, best match first: near them
-- in trophies, otherwise at random. Never their own, one whose questions they
-- have had, or one by a player with the same name (seats in a room go by name).
create function public.duel_rivals(p_google_id text, p_name text, p_trophies int)
returns jsonb
language sql volatile
set search_path = ''
as $$
  select coalesce(jsonb_agg(to_jsonb(r) - 'place' order by r.place), '[]'::jsonb)
  from (
    select s.deck, s.topic, s.questions, s.answers, s.correct, l.display_name as name, w.trophies,
           floor(extract(epoch from now() - s.created_at) / 86400)::int as days,
           row_number() over (order by abs(w.trophies - p_trophies) / 100, random()) as place
    from (
      select * from public.saved_duels
      where playable and google_id <> p_google_id
        and deck not in (select deck from public.saved_duels where google_id = p_google_id)
      order by created_at desc limit 500
    ) s
    join public.player_wallets w using (google_id)
    join public.leaderboard l using (google_id)
    where l.display_name <> '' and lower(trim(l.display_name)) <> lower(trim(p_name))
    order by place limit 5
  ) r;
$$;

revoke all on function public.duel_save(text, uuid, text, jsonb, jsonb, int, boolean),
  public.duel_rivals(text, text, int) from public, anon, authenticated;
grant execute on function public.duel_save(text, uuid, text, jsonb, jsonb, int, boolean),
  public.duel_rivals(text, text, int) to service_role;

commit;
