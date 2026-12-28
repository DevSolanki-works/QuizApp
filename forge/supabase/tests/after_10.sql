\o /dev/null
select public.expect('players cannot read codes','authenticated','a','select * from public.friend_codes','denied');
select public.expect('nor who is friends with whom','authenticated','a','select * from public.friendships','denied');
select public.expect('nor make friends themselves','authenticated','a','insert into public.friendships (asker, asked) values (''ben'', ''ana'')','denied');
select public.expect('nor see a board','anon',null,'select public.friends_board(''ana'', ''2027-01-06'')','denied');
select public.expect('nor ask in someone''s name','authenticated','a','select public.friend_ask(''ben'', ''ANA22222'')','denied');
select public.expect('nor accept','authenticated','a','select public.friend_accept(''ben'', 1)','denied');
select public.expect('nor remove','authenticated','a','select public.friend_remove(''ben'', 1)','denied');
select public.expect('nor take a code','authenticated','a','select public.friend_code(''ben'', ''X'')','denied');

begin; set local role service_role;
create function pg_temp.pair() returns bigint language sql as 'select max(id) from public.friendships';
create function pg_temp.friends_of(who text) returns text language sql as
  $$ select string_agg(p ->> 'name', ' ' order by p ->> 'name')
     from jsonb_array_elements(public.friends_board(who, '2027-01-06') -> 'players') p where p ->> 'you' = 'false' $$;

select public.is('a first code', public.friend_code('ana', 'ANA22222'), 'ANA22222');
select public.is('stays', public.friend_code('ana', 'OTHER222'), 'ANA22222');
select public.is('a taken one is refused', public.friend_code('ben', 'ANA22222'), null);
select public.is('so another is tried', public.friend_code('ben', 'BEN22222'), 'BEN22222');
select public.is('also when replacing', public.friend_code('ben', 'ANA22222', true), null);
select public.is('and the old one stays', public.friend_code('ben', 'X'), 'BEN22222');
select public.is('unknown accounts get none', public.friend_code('nobody', 'NOBODY22'), null);
select public.friend_code('apple:cat', 'CAT22222');

select public.is('no such code', public.friend_ask('ana', 'WRONG222'), 'unknown');
select public.is('your own', public.friend_ask('ana', 'ANA22222'), 'self');
select public.is('asking', public.friend_ask('ana', 'BEN22222'), 'asked');
select public.is('asking twice changes nothing', public.friend_ask('ana', 'BEN22222'), 'asked');
select public.is('asking shows no results yet', pg_temp.friends_of('ana'), null);
select public.is('the other one sees a request', public.friends_board('ben', '2027-01-06') #>> '{requests,0,name}', 'Ana');
select public.is('and the asker what they sent', public.friends_board('ana', '2027-01-06') #>> '{sent,0,name}', 'Ben');
select public.is('you cannot accept for them', public.friend_accept('ana', pg_temp.pair())::text, 'false');
select public.is('nor can anyone else', public.friend_accept('apple:cat', pg_temp.pair())::text, 'false');
select public.is('they can', public.friend_accept('ben', pg_temp.pair())::text, 'true');
select public.is('once', public.friend_accept('ben', pg_temp.pair())::text, 'false');
select public.is('both are friends', pg_temp.friends_of('ana') || ' ' || pg_temp.friends_of('ben'), 'Ben Ana');
select public.is('asking a friend', public.friend_ask('ben', 'ANA22222'), 'friends');
select public.is('a stranger sees nobody', pg_temp.friends_of('apple:cat'), null);
select public.friend_remove('apple:cat', pg_temp.pair());
select public.is('and cannot part friends', pg_temp.friends_of('ana'), 'Ben');

-- Wednesday 6 January 2027; its week began on the 4th.
select public.daily_finish('2027-01-03', 'ben', 9000, 9), public.daily_finish('2027-01-04', 'ben', 5000, 7),
  public.daily_finish('2027-01-06', 'ben', 6000, 8), public.daily_finish('2027-01-06', 'apple:cat', 1, 1);
select public.is('results of the day and the week', (
  select (p -> 'today')::text || (p -> 'week')::text from jsonb_array_elements(public.friends_board('ana', '2027-01-06') -> 'players') p
  where p ->> 'name' = 'Ben'), '{"score": 6000, "correct": 8}{"days": 2, "score": 11000}');
select public.is('nothing played', (
  select (p ->> 'today') is null and (p #>> '{week,days}') = '0' from jsonb_array_elements(public.friends_board('ana', '2027-01-06') -> 'players') p
  where p ->> 'you' = 'true')::text, 'true');

select public.friend_remove('ana', pg_temp.pair());
select public.is('removing works for both', coalesce(pg_temp.friends_of('ana'), pg_temp.friends_of('ben')), null);
select public.is('the removed one cannot ask again', public.friend_ask('ben', 'ANA22222'), 'refused');
select public.is('and is not shown as a request', public.friends_board('ana', '2027-01-06') ->> 'requests', '[]');
select public.is('who removed them can', public.friend_ask('ana', 'BEN22222'), 'asked');
select public.is('asking each other makes friends', public.friend_ask('ben', 'ANA22222'), 'friends');

select public.friend_ask('apple:cat', 'ANA22222');
select public.friend_remove('apple:cat', pg_temp.pair());
select public.is('a request taken back can be sent again', public.friend_ask('apple:cat', 'ANA22222'), 'asked');
select public.friend_remove('ana', pg_temp.pair());
select public.is('a request turned down cannot', public.friend_ask('apple:cat', 'ANA22222'), 'refused');

select public.is('a new code', public.friend_code('ana', 'NEWANA22', true), 'NEWANA22');
select public.is('ends the old one', public.friend_ask('apple:cat', 'ANA22222'), 'unknown');
select public.is('and keeps friends', pg_temp.friends_of('ana'), 'Ben');
select public.is('no account IDs get out', (public.friends_board('ben', '2027-01-06')::text like '%apple:%')::text, 'false');

insert into public.player_wallets (google_id, coins, trophies, tickets_today) select 'p' || i, 0, 0, 0 from generate_series(1, 100) i;
insert into public.friendships (asker, asked, status) select 'p' || i, 'apple:cat', 'refused' from generate_series(1, 100) i;
select public.is('people you turned down do not count', public.friend_ask('ben', 'CAT22222'), 'asked');
select public.friend_remove('ben', pg_temp.pair());
update public.friendships set status = 'asked' where asked = 'apple:cat';
select public.is('a full list takes no more', public.friend_ask('ben', 'CAT22222'), 'full');

select public.wallet_delete('ana');
select public.is('deleting an account ends its friendships', pg_temp.friends_of('ben'), null);
select public.is('and its code', public.friend_ask('ben', 'NEWANA22'), 'unknown');
rollback;
\o
