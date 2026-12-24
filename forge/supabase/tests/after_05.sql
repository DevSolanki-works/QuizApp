\o /dev/null
select public.is('everyone has a wallet and nobody''s balance moved',
  (select string_agg(w.google_id || w.coins || '/' || w.trophies || '=' || l.coins || '/' || l.trophies, ' ' order by w.google_id)
     from public.player_wallets w join public.leaderboard l using (google_id)),
  'ana500/60=500/60 apple:cat100/50=100/50 ben300/50=300/50');
begin; select public.as_player('b');
delete from public.leaderboard where google_id = 'ben';
reset role; delete from public.player_wallets where google_id = 'ben'; select public.as_player('b');
insert into public.leaderboard (google_id, display_name, coins, trophies) values ('ben', 'Ben', 99999, 999);
update public.leaderboard set coins = 99999 where google_id = 'ben';
select public.is('a new player gets a wallet at once', (select coins::text from public.leaderboard where google_id = 'ben'), '200');
rollback;
\o
