\o /dev/null
select public.expect('players cannot save a result','authenticated','a','select public.daily_save(''2027-01-02'', ''ana'', 9999, 10)','denied');
select public.expect('players cannot ask for a streak','anon',null,'select public.daily_streak(''2027-01-02'', ''ana'')','denied');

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
\o
