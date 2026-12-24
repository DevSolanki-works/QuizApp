-- Opens a wallet for everyone who doesn't have one yet, so nobody can raise
-- their balance before the server first sees them. Run it once the server is
-- live with WALLETS_IN_DATABASE=true. Balances stay exactly as they are.

begin;
lock table public.leaderboard in share row exclusive mode;
select count(*) as players from public.leaderboard l, lateral public.wallet_open(l.google_id);
update private.wallet_settings set all_opened = true;
commit;
