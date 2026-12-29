-- Tells the AI more about what a topic already holds: up to 150 questions instead
-- of 60, each with its answer, as "question → answer". Without the answers it
-- wrote the same facts again in new words. Replaces bank_draw from
-- 07_question_bank.sql; only "known" differs. Works with the server before and after.

begin;

-- Take up to p_count saved questions that none of these players has had.
-- Pass p_topic once the AI has named the topic behind an unknown wording.
-- A topic that holds 150 questions is full: then the ones these players had
-- longest ago come back, instead of paying for more.
create or replace function public.bank_draw(p_wording text, p_players text[], p_count int, p_topic text default null)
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
    -- What the AI should not write again, when more are needed, with the answers.
    'known', (
      select coalesce(jsonb_agg(question || ' → ' || (options ->> correct_index)), '[]'::jsonb) from (
        select question, options, correct_index from public.bank_questions
        where topic = v_topic order by id desc limit 150
      ) latest
    )
  );
end;
$$;

commit;
