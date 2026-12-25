\o /dev/null
select public.expect('players cannot read tomorrow''s questions','authenticated','a','select * from public.daily_challenges','denied');
select public.expect('players cannot read results','anon',null,'select * from public.daily_results','denied');
select public.expect('players cannot ask for the questions','authenticated','a','select public.daily_questions(''2027-01-02'')','denied');
select public.expect('players cannot set the questions','authenticated','a','select public.daily_open(''2027-01-02'', ''[]'')','denied');
select public.expect('players cannot save a result','authenticated','a','select public.daily_finish(''2027-01-02'', ''ana'', 9999, 10)','denied');
select public.expect('players cannot call the standing','anon',null,'select public.daily_standing(''2027-01-02'')','denied');

begin; set local role service_role;
select public.is('a new day has no questions', public.daily_questions('2027-01-01') ->> 'questions', null);
select public.daily_open('2027-01-01', '[{"question": "Q1"}]');
select public.is('the first set stays', public.daily_open('2027-01-01', '[{"question": "Q2"}]') -> 0 ->> 'question', 'Q1');
select public.is('later days know what was asked', public.daily_questions('2027-01-02') ->> 'recent', '["Q1"]');
select public.is('for 60 days', public.daily_questions('2027-04-01') ->> 'recent', '[]');

select public.is('a result is saved', public.daily_finish('2027-01-01', 'ana', 5000, 8)::text, 'true');
select public.is('only the first one', public.daily_finish('2027-01-01', 'ana', 9000, 10)::text, 'false');
select public.is('unknown accounts are not', public.daily_finish('2027-01-01', 'nobody', 9000, 10)::text, 'false');
select public.daily_finish('2027-01-01', 'ben', 5000, 7);
select public.daily_finish('2027-01-01', 'apple:cat', 100, 1);
select public.is('equal scores share a place', public.daily_standing('2027-01-01', 'ben') -> 'mine' ->> 'rank', '1');
select public.is('and the next one is third', public.daily_standing('2027-01-01', 'apple:cat') -> 'mine' ->> 'rank', '3');
select public.is('the top is marked with who is asking',
  (select string_agg((t ->> 'name') || (t ->> 'you'), ' ') from jsonb_array_elements(public.daily_standing('2027-01-01', 'ben') -> 'top') t),
  'Anafalse Bentrue Catfalse');
select public.is('no account IDs get out', (public.daily_standing('2027-01-01')::text like '%apple:%')::text, 'false');
select public.is('someone who has not played has no place', public.daily_standing('2027-01-02', 'ana') ->> 'mine', null);

select public.wallet_delete('ana');
select public.is('deleting an account deletes its results', public.daily_standing('2027-01-01') ->> 'players', '2');
rollback;
\o
