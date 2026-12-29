-- What the app's lbCreatePlayer() and lbRename() do (supabase-client.js).
-- That nobody can rename another player is checked in after_01.sql.

\o /dev/null
begin; select public.as_player('b');
insert into public.leaderboard (google_id, display_name, coins, trophies) values ('ben', 'Player1234', 9999, 9999) on conflict (google_id) do nothing;
select public.is('an existing player keeps their name', (select display_name from public.leaderboard where google_id = 'ben'), 'Ben');
update public.leaderboard set display_name = 'Quiz Panda' where google_id = 'ben';
select public.is('a player renames themselves', (select display_name from public.leaderboard where google_id = 'ben'), 'Quiz Panda');
reset role;
select public.is('balances stay as they were', (select l.coins || ' ' || l.trophies from public.leaderboard l where google_id = 'ben'),
  (select w.coins || ' ' || w.trophies from public.player_wallets w where google_id = 'ben'));
rollback;
\o
