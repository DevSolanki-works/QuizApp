\o /dev/null
select public.expect('players cannot save a result','authenticated','a','select public.daily_save(''2027-01-02'', ''ana'', 9999, 10)','denied');
select public.expect('players cannot ask for a streak','anon',null,'select public.daily_streak(''2027-01-02'', ''ana'')','denied');
select public.expect('players cannot get a run back themselves','authenticated','a','select public.daily_rescue(''2027-01-02'', ''ana'')','denied');
select public.expect('nor write one','authenticated','a','insert into public.daily_rescues values (''2027-01-02'', ''ana'')','denied');
select public.expect('players cannot clear streaks','authenticated','a','select public.clear_ended_streaks()','denied');

begin; set local role service_role;
select public.is('no games, no streak', public.daily_streak('2027-01-01', 'ana')::text, '0');
select public.is('the first day', public.daily_save('2027-01-01', 'ana', 5000, 8)::text, '1');
select public.is('only one result a day', public.daily_save('2027-01-01', 'ana', 9000, 10)::text, null);
select public.is('the second day', public.daily_save('2027-01-02', 'ana', 5000, 8)::text, '2');
select public.is('the third day', public.daily_save('2027-01-03', 'ana', 5000, 8)::text, '3');
select public.is('it waits a day', public.daily_streak('2027-01-04', 'ana')::text, '3');
select public.is('and no longer', public.daily_streak('2027-01-05', 'ana')::text, '0');
select public.is('after a missed day it starts again', public.daily_save('2027-01-05', 'ana', 5000, 8)::text, '1');
select public.is('older days can still be asked for', public.daily_streak('2027-01-03', 'ana')::text, '3');
select public.is('others have their own', public.daily_streak('2027-01-05', 'ben')::text, '0');
select public.is('unknown accounts have none', public.daily_save('2027-01-05', 'nobody', 1, 1)::text, null);
rollback;

begin; set local role service_role;
select public.daily_save(d::date, 'ana', 5000, 8) from generate_series('2027-01-01'::date, '2027-01-02', '1 day') d;
select public.is('nothing to get back while it runs', public.daily_lost_streak('2027-01-03', 'ana')::text, '0');
select public.is('one missed day can be got back', public.daily_lost_streak('2027-01-04', 'ana')::text, '2');
select public.is('two cannot', public.daily_lost_streak('2027-01-05', 'ana')::text, '0');
select public.is('too late', public.daily_rescue('2027-01-05', 'ana')::text, 'false');
select public.is('in time', public.daily_rescue('2027-01-04', 'ana')::text, 'true');
select public.is('only once', public.daily_rescue('2027-01-04', 'ana')::text, 'false');
select public.is('the run is back', public.daily_streak('2027-01-04', 'ana')::text, '2');
select public.is('missing the next day too ends it', public.daily_streak('2027-01-05', 'ana')::text, '0');
select public.is('for good', public.daily_lost_streak('2027-01-05', 'ana')::text, '0');
select public.is('playing goes on from there', public.daily_save('2027-01-04', 'ana', 5000, 8)::text, '3');
select public.is('a second gap can be got back too', public.daily_rescue('2027-01-06', 'ana')::text, 'true');
select public.is('and still counts', public.daily_save('2027-01-06', 'ana', 5000, 8)::text, '4');
select public.daily_save('2027-01-01', 'ben', 1, 1), public.daily_save('2027-01-03', 'ben', 1, 1);
select public.is('not after playing', public.daily_lost_streak('2027-01-03', 'ben')::text, '0');
rollback;

begin; set local role service_role;
update public.leaderboard set daily_streak = 9, last_played_date = (now() at time zone 'utc')::date
  - case google_id when 'ana' then 3 else 2 end;
select public.is('only ended streaks are cleared', public.clear_ended_streaks()::text, '1');
select public.is('ana played 3 days ago', (select daily_streak::text from public.leaderboard where google_id = 'ana'), '0');
select public.is('ben 2 days ago', (select daily_streak::text from public.leaderboard where google_id = 'ben'), '9');
rollback;
\o
