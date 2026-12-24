-- Moves balances into player_wallets, which only the server can touch. The
-- leaderboard row becomes a copy: whatever an app writes there, the wallet's
-- numbers win. Changes nothing until the server opens the first wallet, so run
-- it before deploying a server with WALLETS_IN_DATABASE=true. See README.md.

begin;

create table public.player_wallets (
  google_id              text primary key,
  coins                  numeric not null check (coins >= 0),
  trophies               int     not null check (trophies >= 0),
  tickets_today          int     not null check (tickets_today >= 0), -- a lasting balance, despite the name
  ad_tickets_used_today  int     not null default 0,
  last_ticket_date       text    not null default '',
  last_reward_date       text    not null default '',
  reward_day             int     not null default 0 check (reward_day between 0 and 7),
  reward_cycle_completed boolean not null default false,
  data                   jsonb   not null default '{}', -- power-ups, lucky draw, free games, tutorial
  version                bigint  not null default 0,    -- lets the server notice a change made since it read
  last_op                text    not null default '',   -- lets the server recognise its own save after a timeout
  updated_at             timestamptz not null default now()
);
alter table public.player_wallets enable row level security;
revoke all on public.player_wallets from public, anon, authenticated;
grant select, insert, update, delete on public.player_wallets to service_role;

-- False until 05_finish_wallets.sql has opened a wallet for everyone.
create table private.wallet_settings (all_opened boolean not null);
insert into private.wallet_settings values (false);

-- Return a player's wallet, opening it from their leaderboard row the first
-- time. Returns no row for an ID that has never signed in.
create function public.wallet_open(p_google_id text)
returns setof public.player_wallets
language plpgsql
set search_path = ''
as $$
begin
  return query select * from public.player_wallets where google_id = p_google_id;
  if found then return; end if;

  insert into public.player_wallets (google_id, coins, trophies, tickets_today, ad_tickets_used_today,
                                     last_ticket_date, last_reward_date, reward_day, reward_cycle_completed)
  select google_id, greatest(coalesce(coins, 0), 0), greatest(coalesce(trophies, 0), 0),
         greatest(coalesce(tickets_today, 0), 0), greatest(coalesce(ad_tickets_used_today, 0), 0),
         coalesce(last_ticket_date, ''), coalesce(last_reward_date, ''),
         least(greatest(coalesce(reward_day, 0), 0), 7), coalesce(reward_cycle_completed, false)
  from public.leaderboard where google_id = p_google_id
  on conflict (google_id) do nothing;
  return query select * from public.player_wallets where google_id = p_google_id;
end $$;

-- Remove everything the game holds about a player.
create function public.wallet_delete(p_google_id text)
returns void
language sql
set search_path = ''
as $$
  delete from public.leaderboard    where google_id = p_google_id;
  delete from public.player_wallets where google_id = p_google_id;
$$;

revoke all on function public.wallet_open(text), public.wallet_delete(text) from public, anon, authenticated;
grant execute on function public.wallet_open(text), public.wallet_delete(text) to service_role;

-- Give the next daily reward, once per date. The app sends its own local date,
-- so a day either side of UTC is accepted; anything else changes nothing.
create function private.claim_daily_reward(p_google_id text, p_date text)
returns void
language plpgsql
set search_path = ''
as $$
declare
  w public.player_wallets;
  next_day int;
  today date := (now() at time zone 'utc')::date;
begin
  if p_date not in ((today - 1)::text, today::text, (today + 1)::text) then return; end if;
  select * into w from public.player_wallets where google_id = p_google_id for update;
  if not found or p_date <= w.last_reward_date then return; end if;
  next_day := w.reward_day % 7 + 1;
  update public.player_wallets set
    coins                  = coins + (array[10, 20, 30, 40, 50, 60, 100])[next_day],
    tickets_today          = tickets_today + (array[1, 1, 1, 1, 2, 3, 5])[next_day],
    reward_day             = next_day,
    reward_cycle_completed = reward_cycle_completed or next_day = 7,
    last_reward_date       = p_date,
    version                = version + 1,
    updated_at             = now()
  where google_id = p_google_id;
end $$;

-- Every app version claims the daily reward by writing its own leaderboard row,
-- and saves balances there too. Turn that write into a claim, then put the real
-- numbers back.
create function private.guard_leaderboard()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  w public.player_wallets;
  opened boolean := (select all_opened from private.wallet_settings);
begin
  if tg_op = 'INSERT' then
    -- "insert ... on conflict do update" gets here first, then runs as an update.
    if exists (select 1 from public.leaderboard where google_id = new.google_id) then return new; end if;
    select * into w from public.player_wallets where google_id = new.google_id;
    if not found then
      new.coins := 200; new.trophies := 50; new.tickets_today := 3; new.ad_tickets_used_today := 0;
      new.last_ticket_date := ''; new.last_reward_date := ''; new.reward_day := 0; new.reward_cycle_completed := false;
      if opened then
        insert into public.player_wallets (google_id, coins, trophies, tickets_today)
        values (new.google_id, new.coins, new.trophies, new.tickets_today)
        on conflict (google_id) do nothing;
      end if;
      return new;
    end if;
  else
    if new.google_id is distinct from old.google_id then
      raise exception 'google_id cannot be changed' using errcode = 'insufficient_privilege';
    end if;
    select * into w from public.player_wallets where google_id = new.google_id;
    if not found then return new; end if;
    -- Compared with the old row too, or a hand edit or a restored backup of the
    -- wallet would count as a claim when it is copied here.
    if new.last_reward_date is distinct from old.last_reward_date
       and new.last_reward_date is distinct from w.last_reward_date then
      perform private.claim_daily_reward(new.google_id, new.last_reward_date);
      select * into w from public.player_wallets where google_id = new.google_id;
    end if;
  end if;

  new.coins := w.coins; new.trophies := w.trophies; new.tickets_today := w.tickets_today;
  new.ad_tickets_used_today := w.ad_tickets_used_today; new.last_ticket_date := w.last_ticket_date;
  new.last_reward_date := w.last_reward_date; new.reward_day := w.reward_day;
  new.reward_cycle_completed := w.reward_cycle_completed;
  return new;
end $$;

create trigger guard_leaderboard before insert or update on public.leaderboard
  for each row execute function private.guard_leaderboard();

-- Copy each wallet change to the leaderboard; the guard above fills in the numbers.
create function private.copy_wallet_to_leaderboard()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  update public.leaderboard set updated_at = now() where google_id = new.google_id;
  return null;
end $$;

-- Not when the change came from the guard, which is already writing that row.
create trigger copy_wallet_to_leaderboard after insert or update on public.player_wallets
  for each row when (pg_trigger_depth() = 0) execute function private.copy_wallet_to_leaderboard();

revoke all on function private.claim_daily_reward(text, text), private.guard_leaderboard(),
  private.copy_wallet_to_leaderboard() from public;

commit;
