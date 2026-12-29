\o /dev/null
select public.expect('players cannot ask for ranks past the server','anon',null,'select public.daily_ranks(''2027-01-06'', ''today'')','denied');
select public.expect('the friends board is still closed','anon',null,'select public.friends_board(''ana'', ''2027-01-06'')','denied');

begin; set local role service_role;
create function pg_temp.ranks(by text) returns text language sql as
  $$ select string_agg((r ->> 'place') || (r ->> 'name') || (r ->> 'value'), ' ' order by r ->> 'place', r ->> 'name')
     from jsonb_array_elements(public.daily_ranks('2027-01-06', by) -> 'top') r $$;
-- Wednesday 6 January 2027; its week began on the 4th.
select public.is('nobody yet', public.daily_ranks('2027-01-06', 'streak') ->> 'top', '[]');
select public.daily_finish('2027-01-03', 'ana', 9000, 9), public.daily_finish('2027-01-04', 'ana', 5000, 7),
  public.daily_finish('2027-01-05', 'ana', 1000, 2), public.daily_finish('2027-01-04', 'ben', 7000, 8),
  public.daily_finish('2027-01-06', 'ben', 6000, 8), public.daily_finish('2027-01-06', 'apple:cat', 6000, 6);
select public.is('today, a tie shares the place', pg_temp.ranks('today'), '1Ben6000 1Cat6000');
select public.is('the week', pg_temp.ranks('week'), '1Ben13000 2Ana6000 2Cat6000');
select public.is('days in a row, also before playing today', pg_temp.ranks('streak'), '1Ana3 2Ben1 2Cat1');
select public.is('your own place', public.daily_ranks('2027-01-06', 'week', 'ana') ->> 'mine', '{"place": 2, "value": 6000, "detail": 2}');
select public.is('none without a result', public.daily_ranks('2027-01-06', 'today', 'ana') ->> 'mine', null);
select public.is('an unknown kind is empty', public.daily_ranks('2027-01-06', 'coins') ->> 'top', '[]');
select public.is('no account IDs get out', (public.daily_ranks('2027-01-06', 'today', 'ana')::text like '%apple:%')::text, 'false');
insert into public.daily_rescues values ('2027-01-05', 'ben');
select public.is('a day got back keeps the run', pg_temp.ranks('streak'), '1Ana3 2Ben2 3Cat1');

select public.friend_code('ben', 'BEN22222');
select public.friend_ask('ana', 'BEN22222');
select public.friend_accept('ben', (select max(id) from public.friendships));
select public.is('friends compare more', (
  select concat_ws(' ', p ->> 'streak', p ->> 'coins' = (select coins::text from public.leaderboard where google_id = 'ben'),
    p ->> 'trophies' = (select trophies::text from public.leaderboard where google_id = 'ben'), p #>> '{today,score}')
  from jsonb_array_elements(public.friends_board('ana', '2027-01-06') -> 'players') p where p ->> 'name' = 'Ben'), '2 t t 6000');
rollback;
\o
