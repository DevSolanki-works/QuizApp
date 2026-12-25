-- The question bank: custom-topic questions the AI wrote, saved for later players.
-- Only the server can use it. Adds new things only; touches nothing that exists
-- except for one trigger on question_reports.

begin;

create table public.bank_questions (
  id            bigint generated always as identity primary key,
  topic         text not null,     -- the topic's usual name and language, e.g. 'indian premier league|english'
  question      text not null,
  options       jsonb not null,
  correct_index smallint not null check (correct_index between 0 and 3),
  source        text not null,     -- the model that wrote it
  created_at    timestamptz not null default now(),
  reported      boolean not null default false,  -- set by a player's report; never served while true
  unique (topic, question)
);
create index on public.bank_questions (question);

-- What players typed, and which topic it means.
create table public.bank_wordings (
  wording text primary key,
  topic   text not null
);

-- Which player was given which question. Goes with the player's account.
create table public.bank_seen (
  google_id   text not null references public.player_wallets on delete cascade,
  question_id bigint not null references public.bank_questions on delete cascade,
  seen_at     timestamptz not null default now(),
  primary key (question_id, google_id)
);
create index on public.bank_seen (google_id);

alter table public.bank_questions enable row level security;
alter table public.bank_wordings  enable row level security;
alter table public.bank_seen      enable row level security;
revoke all on public.bank_questions, public.bank_wordings, public.bank_seen from anon, authenticated;
grant select, insert, update, delete on public.bank_questions, public.bank_wordings, public.bank_seen to service_role;

-- Remember that these players were given these questions. Guests have no wallet
-- and are skipped.
create function public.bank_mark_seen(p_ids bigint[], p_players text[])
returns void
language sql
set search_path = ''
as $$
  insert into public.bank_seen (google_id, question_id)
  select w.google_id, q.id
  from public.player_wallets w cross join unnest(p_ids) as q (id)
  where w.google_id = any (p_players)
  on conflict (question_id, google_id) do update set seen_at = now();
$$;

-- Take up to p_count saved questions that none of these players has had.
-- Pass p_topic once the AI has named the topic behind an unknown wording.
-- A topic that holds 150 questions is full: then the ones these players had
-- longest ago come back, instead of paying for more.
create function public.bank_draw(p_wording text, p_players text[], p_count int, p_topic text default null)
returns jsonb
language plpgsql
set search_path = ''
as $$
declare
  v_topic text := coalesce(p_topic, (select topic from public.bank_wordings where wording = p_wording));
  v_full  boolean;
  v_ids   bigint[];
begin
  if v_topic is null then
    return jsonb_build_object('topic', null, 'questions', '[]'::jsonb, 'known', '[]'::jsonb);
  end if;

  select count(*) >= 150 into v_full
  from public.bank_questions
  where topic = v_topic and not reported and created_at > now() - interval '1 year';

  select coalesce(array_agg(id), '{}') into v_ids from (
    select q.id
    from public.bank_questions q
    left join public.bank_seen s on s.question_id = q.id and s.google_id = any (p_players)
    where q.topic = v_topic and not q.reported and q.created_at > now() - interval '1 year'
    group by q.id
    having v_full or max(s.seen_at) is null
    order by max(s.seen_at) nulls first, random()
    limit p_count
  ) picked;

  perform public.bank_mark_seen(v_ids, p_players);

  -- Next time this wording is found without asking the AI.
  if p_topic is not null and v_ids <> '{}' then
    insert into public.bank_wordings (wording, topic) values (p_wording, p_topic)
    on conflict (wording) do nothing;
  end if;

  return jsonb_build_object(
    'topic', v_topic,
    'questions', (
      select coalesce(jsonb_agg(jsonb_build_object(
        'question', question, 'options', options, 'correct_index', correct_index, 'source', source
      ) order by random()), '[]'::jsonb)
      from public.bank_questions where id = any (v_ids)
    ),
    -- What the AI should not write again, when more are needed.
    'known', (
      select coalesce(jsonb_agg(question), '[]'::jsonb) from (
        select question from public.bank_questions where topic = v_topic order by id desc limit 60
      ) latest
    )
  );
end;
$$;

-- Save new questions that these players are being given right now.
create function public.bank_save(p_wording text, p_topic text, p_questions jsonb, p_players text[])
returns void
language plpgsql
set search_path = ''
as $$
begin
  insert into public.bank_wordings (wording, topic) values (p_wording, p_topic)
  on conflict (wording) do nothing;

  insert into public.bank_questions (topic, question, options, correct_index, source, reported)
  select p_topic, n.question, n.options, n.correct_index, n.source,
         -- It may have been reported before it was saved.
         exists (select from public.question_reports r where r.question = n.question)
  from jsonb_to_recordset(p_questions) as n (question text, options jsonb, correct_index smallint, source text)
  on conflict (topic, question) do nothing;

  perform public.bank_mark_seen(
    (select array_agg(q.id) from public.bank_questions q
     where q.topic = p_topic and q.question in (select e ->> 'question' from jsonb_array_elements(p_questions) e)),
    p_players);
end;
$$;

revoke all on function public.bank_mark_seen(bigint[], text[]), public.bank_draw(text, text[], int, text),
  public.bank_save(text, text, jsonb, text[]) from public, anon, authenticated;
grant execute on function public.bank_mark_seen(bigint[], text[]), public.bank_draw(text, text[], int, text),
  public.bank_save(text, text, jsonb, text[]) to service_role;

-- One report takes a question out of the bank until someone puts it back.
create function private.pull_reported_question()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  update public.bank_questions set reported = true where question = new.question;
  return new;
end;
$$;
create trigger pull_reported_question after insert on public.question_reports
  for each row execute function private.pull_reported_question();

commit;
