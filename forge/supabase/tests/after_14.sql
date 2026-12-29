\o /dev/null
select public.expect('players still cannot draw questions','authenticated','a','select public.bank_draw(''ipl'', ''{}'', 10, null, ''easy'')','denied');

begin; set local role service_role;
create function pg_temp.of_level(level text, first int, last int) returns jsonb language sql as $f$
  select jsonb_agg(jsonb_build_object('question', 'L' || n, 'options', '["a","b","c","d"]'::jsonb, 'correct_index', 1, 'source', 'haiku', 'level', level))
  from generate_series(first, last) n $f$;
create function pg_temp.drawn(who text[], level text) returns int language sql as $f$
  select jsonb_array_length(public.bank_draw('levels', who, 10, null, level) -> 'questions') $f$;

select public.bank_save('levels', 'levels|english', pg_temp.of_level('easy', 1, 3), '{}');
select public.bank_save('levels', 'levels|english', pg_temp.of_level('hard', 4, 8), '{}');
select public.bank_save('levels', 'levels|english', pg_temp.of_level('', 9, 9) || '[{"question":"L10","options":["a","b","c","d"],"correct_index":0,"source":"haiku"}]', '{}');
select public.is('easy gets only easy', pg_temp.drawn('{ana}', 'easy')::text, '3');
select public.is('and once', pg_temp.drawn('{ana}', 'easy')::text, '0');
select public.is('hard gets only hard', pg_temp.drawn('{ana}', 'hard')::text, '5');
select public.is('no level means medium', pg_temp.drawn('{ana}', 'medium')::text, '2');
select public.is('an older server gets every level', pg_temp.drawn('{ben}', null)::text, '10');
select public.is('the AI is told of every level',
  jsonb_array_length(public.bank_draw('levels', '{ana}', 10, null, 'easy') -> 'known')::text, '10');
select public.bank_save('levels', 'levels|english', pg_temp.of_level('easy', 11, 157), '{ana}');
select public.is('a full level starts again', pg_temp.drawn('{ana}', 'easy')::text, '10');
select public.is('but the others do not', pg_temp.drawn('{ana}', 'hard')::text, '0');
rollback;
\o
