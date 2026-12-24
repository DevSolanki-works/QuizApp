-- Goes back to balances kept by the app. First deploy the server with
-- WALLETS_IN_DATABASE=false. Coins, trophies and tickets stay as they are on
-- the leaderboard. Power-ups are kept in private.player_wallets_old.

begin;
drop trigger guard_leaderboard on public.leaderboard;
drop trigger copy_wallet_to_leaderboard on public.player_wallets;
drop function private.guard_leaderboard(), private.copy_wallet_to_leaderboard(),
  private.claim_daily_reward(text, text), public.wallet_open(text), public.wallet_delete(text);
drop table private.wallet_settings;
drop table if exists private.player_wallets_old;
alter table public.player_wallets set schema private;
alter table private.player_wallets rename to player_wallets_old;
alter table private.player_wallets_old rename constraint player_wallets_pkey to player_wallets_old_pkey;
commit;
