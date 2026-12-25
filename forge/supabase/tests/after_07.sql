\o /dev/null
select public.expect('players cannot read the bank','authenticated','a','select * from public.bank_questions','denied');
select public.expect('public cannot read who saw what','anon',null,'select * from public.bank_seen','denied');
select public.expect('players cannot read wordings','authenticated','a','select * from public.bank_wordings','denied');
select public.expect('players cannot draw questions','authenticated','a','select public.bank_draw(''ipl'', ''{}'', 10)','denied');
select public.expect('players cannot save questions','authenticated','a','select public.bank_save(''ipl'', ''ipl|english'', ''[]'', ''{}'')','denied');
select public.expect('players cannot mark questions','authenticated','a','select public.bank_mark_seen(''{1}'', ''{ana}'')','denied');

begin; set local role service_role;
create function pg_temp.some(first int, last int) returns jsonb language sql as $f$
  select jsonb_agg(jsonb_build_object('question', 'Q' || n, 'options', '["a","b","c","d"]'::jsonb, 'correct_index', 1, 'source', 'haiku'))
  from generate_series(first, last) n $f$;
create function pg_temp.drawn(who text[], how_many int default 10, words text default 'ipl') returns int language sql as $f$
  select jsonb_array_length(public.bank_draw(words, who, how_many) -> 'questions') $f$;

select public.is('an unknown wording has no topic', public.bank_draw('ipl', '{ana}', 10) ->> 'topic', null);
select public.bank_save('ipl', 'ipl|english', pg_temp.some(1, 10), '{ana,a guest}');
select public.is('Ana has just had them all', pg_temp.drawn('{ana}')::text, '0');
select public.is('the AI is told what exists', jsonb_array_length(public.bank_draw('ipl', '{ana}', 10) -> 'known')::text, '10');
select public.is('a room with Ana gets nothing she had', pg_temp.drawn('{ana,ben}')::text, '0');
select public.is('Ben gets four', pg_temp.drawn('{ben}', 4)::text, '4');
select public.is('then only the other six', pg_temp.drawn('{ben}')::text, '6');
select public.is('guests always get some', pg_temp.drawn('{a guest}')::text, '10');
select public.is('a new wording reaches the same topic',
  jsonb_array_length(public.bank_draw('indian premier league', '{apple:cat}', 3, 'ipl|english') -> 'questions')::text, '3');
select public.is('and is remembered', pg_temp.drawn('{apple:cat}', 2, 'indian premier league')::text, '2');

insert into public.question_reports (topic, question, options, correct_index, source) values ('ipl', 'Q1', '[]', 0, 'haiku'), ('ipl', 'Q11', '[]', 0, 'haiku');
select public.is('a report pulls the question', pg_temp.drawn('{a guest}')::text, '9');
select public.bank_save('ipl', 'ipl|english', pg_temp.some(1, 11), '{}');
select public.is('saving again neither repeats nor restores, and an early report counts', pg_temp.drawn('{a guest}', 50)::text, '9');

select public.bank_save('ipl', 'ipl|english', pg_temp.some(12, 152), '{ana}');
select public.is('a full topic starts again', pg_temp.drawn('{ana}')::text, '10');
select public.is('with what was seen longest ago', (select count(*)::text from public.bank_seen where google_id = 'ana'), '151');
update public.bank_questions set created_at = now() - interval '2 years';
select public.is('old questions retire', pg_temp.drawn('{a guest}')::text, '0');

select public.wallet_delete('ana');
select public.is('deleting an account forgets what it saw', (select count(*)::text from public.bank_seen where google_id = 'ana'), '0');
rollback;
\o
