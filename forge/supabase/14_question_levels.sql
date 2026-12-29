-- Easy, medium and hard: each saved question now has a level, and a game takes
-- only questions of the level the player chose. Adds one column; deletes nothing.
-- Replaces bank_draw from 13_known_answers.sql and bank_save from
-- 07_question_bank.sql. The server from before this still works with it.

begin;

-- Questions from before were mixed, mostly medium, and count as that.
alter table public.bank_questions add column level text not null default 'medium'
  check (level in ('easy', 'medium', 'hard'));

-- A new argument makes a new function, so the old one has to go.
drop function public.bank_draw(text, text[], int, text);

-- Take up to p_count saved questions that none of these players has had.
-- Pass p_topic once the AI has named the topic behind an unknown wording.
-- Without p_level, as an older server calls it, every level counts.
-- A topic that holds 150 questions of a level is full: then the ones these
-- players had longest ago come back, instead of paying for more.
create function public.bank_draw(
  p_wording text, p_players text[], p_count int, p_topic text default null, p_level text default null
)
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
  where topic = v_topic and level = coalesce(p_level, level)
    and not reported and created_at > now() - interval '1 year';

  select coalesce(array_agg(id), '{}') into v_ids from (
    select q.id
    from public.bank_questions q
    left join public.bank_seen s on s.question_id = q.id and s.google_id = any (p_players)
    where q.topic = v_topic and q.level = coalesce(p_level, q.level)
      and not q.reported and q.created_at > now() - interval '1 year'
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
        'question', question, 'options', options, 'correct_index', correct_index, 'source', source, 'level', level
      ) order by random()), '[]'::jsonb)
      from public.bank_questions where id = any (v_ids)
    ),
    -- What the AI should not write again, when more are needed, with the answers.
    -- Of every level, or a hard quiz could repeat an easy one.
    'known', (
      select coalesce(jsonb_agg(question || ' → ' || (options ->> correct_index)), '[]'::jsonb) from (
        select question, options, correct_index from public.bank_questions
        where topic = v_topic order by id desc limit 150
      ) latest
    )
  );
end;
$$;

-- Save new questions that these players are being given right now.
create or replace function public.bank_save(p_wording text, p_topic text, p_questions jsonb, p_players text[])
returns void
language plpgsql
set search_path = ''
as $$
begin
  insert into public.bank_wordings (wording, topic) values (p_wording, p_topic)
  on conflict (wording) do nothing;

  insert into public.bank_questions (topic, question, options, correct_index, source, level, reported)
  select p_topic, n.question, n.options, n.correct_index, n.source, coalesce(nullif(n.level, ''), 'medium'),
         -- It may have been reported before it was saved.
         exists (select from public.question_reports r where r.question = n.question)
  from jsonb_to_recordset(p_questions) as n (question text, options jsonb, correct_index smallint, source text, level text)
  on conflict (topic, question) do nothing;

  perform public.bank_mark_seen(
    (select array_agg(q.id) from public.bank_questions q
     where q.topic = p_topic and q.question in (select e ->> 'question' from jsonb_array_elements(p_questions) e)),
    p_players);
end;
$$;

revoke all on function public.bank_draw(text, text[], int, text, text) from public, anon, authenticated;
grant execute on function public.bank_draw(text, text[], int, text, text) to service_role;

commit;
