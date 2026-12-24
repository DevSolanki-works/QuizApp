-- Compare a query's single value with what it should be.
create or replace function public.is(what text, got text, want text) returns void language plpgsql as
  $f$ begin if got is distinct from want then raise exception 'FAILED: % (wanted %, got %)', what, want, got; end if; end $f$;
-- Act as a signed-in player for the rest of the transaction.
create or replace function public.as_player(sub text) returns void language sql as
  $f$ select set_config('request.jwt.claims', json_build_object('sub', '00000000-0000-0000-0000-00000000000' || sub)::text, true),
             set_config('role', 'authenticated', true) $f$;
\o /dev/null

-- Before the server opens a wallet, apps carry on exactly as before.
begin; select public.as_player('a');
update public.leaderboard set coins = 510 where google_id = 'ana';
select public.is('no wallet yet, so the app still saves', (select coins::text from public.leaderboard where google_id = 'ana'), '510');
rollback;

begin; set local role service_role;
select public.is('a wallet opens with the saved balance', (select coins || '/' || trophies || '/' || tickets_today from public.wallet_open('ana')), '500/60/3');
select public.is('an unknown player gets no wallet', (select count(*)::text from public.wallet_open('nobody')), '0');
update public.player_wallets set coins = 700, tickets_today = 9 where google_id = 'ana';
select public.is('a server change reaches the rankings', (select coins || '/' || tickets_today from public.leaderboard where google_id = 'ana'), '700/9');
commit;

select public.expect('players cannot read wallets','authenticated','a','select * from public.player_wallets','denied');
select public.expect('players cannot change wallets','authenticated','a','update public.player_wallets set coins = 9','denied');
select public.expect('players cannot call wallet_open','authenticated','a','select * from public.wallet_open(''ana'')','denied');
select public.expect('players cannot call wallet_delete','authenticated','a','select public.wallet_delete(''ana'')','denied');

begin; select public.as_player('a');
insert into public.leaderboard (google_id, display_name, coins, trophies, tickets_today) values ('ana', 'New name', 99999, 999, 99)
  on conflict (google_id) do update set display_name = excluded.display_name, coins = excluded.coins,
    trophies = excluded.trophies, tickets_today = excluded.tickets_today;
select public.is('an app cannot raise its own balance, but can save a name',
  (select display_name || '/' || coins || '/' || trophies || '/' || tickets_today from public.leaderboard where google_id = 'ana'), 'New name/700/60/9');
rollback;

-- The released apps' daily reward: an upsert of their own row with today's date.
create function public.app_claim(p_date text, p_day int) returns text language sql as $f$
  insert into public.leaderboard (google_id, display_name, last_reward_date, reward_day, coins, trophies)
    values ('ana', 'Ana', p_date, p_day, 5000, 60)
    on conflict (google_id) do update set display_name = excluded.display_name, last_reward_date = excluded.last_reward_date,
      reward_day = excluded.reward_day, coins = excluded.coins, trophies = excluded.trophies
    returning coins || '/' || tickets_today || '/' || reward_day || '/' || last_reward_date $f$;
begin; select public.as_player('a');
select public.is('a claim pays day 1', public.app_claim((now() at time zone 'utc')::date::text, 7),
  '710/10/1/' || (now() at time zone 'utc')::date);
select public.is('a second claim pays nothing', public.app_claim((now() at time zone 'utc')::date::text, 1),
  '710/10/1/' || (now() at time zone 'utc')::date);
select public.is('nor does a made-up date', public.app_claim('2099-01-01', 2), '710/10/1/' || (now() at time zone 'utc')::date);
select public.is('nor does clearing the date', public.app_claim('', 2), '710/10/1/' || (now() at time zone 'utc')::date);
reset role;
select public.is('the wallet was paid too', (select coins || '/' || tickets_today || '/' || version from public.player_wallets where google_id = 'ana'), '710/10/1');
rollback;
begin; select public.as_player('a'); select public.app_claim((now() at time zone 'utc')::date::text, 1); reset role;
update public.player_wallets set coins = 40, last_reward_date = '' where google_id = 'ana';
select public.is('editing a wallet by hand is not a claim', (select coins::text from public.leaderboard where google_id = 'ana'), '40');
rollback;
begin; update public.player_wallets set reward_day = 6 where google_id = 'ana'; select public.as_player('a');
select public.is('day 7 pays the jackpot', public.app_claim((now() at time zone 'utc')::date::text, 1), '800/14/7/' || (now() at time zone 'utc')::date);
rollback;
drop function public.app_claim(text, int);

begin; select public.as_player('b');
delete from public.leaderboard where google_id = 'ben';
insert into public.leaderboard (google_id, display_name, coins, trophies) values ('ben', 'Ben', 99999, 999);
select public.is('a new row always starts with the starter balance', (select coins || '/' || trophies || '/' || tickets_today from public.leaderboard where google_id = 'ben'), '200/50/3');
rollback;
begin; select public.as_player('a');
delete from public.leaderboard where google_id = 'ana';
insert into public.leaderboard (google_id, display_name, coins, trophies) values ('ana', 'Ana', 200, 50);
select public.is('deleting the row does not reset the wallet', (select coins::text from public.leaderboard where google_id = 'ana'), '700');
rollback;
begin; set local role service_role;
select public.wallet_delete('ana');
select public.is('deleting an account removes both', (select (select count(*) from public.leaderboard where google_id = 'ana') || '/' || (select count(*) from public.player_wallets)), '0/0');
rollback;
begin; update public.player_wallets set coins = 500, tickets_today = 3 where google_id = 'ana'; commit;
\o
