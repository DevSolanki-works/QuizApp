#!/usr/bin/env bash
# Run the SQL files against a throwaway local Postgres that mimics Supabase.
# Needs PostgreSQL's server programs; set PGBIN if they aren't on the PATH.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ -n "${PGBIN:-}" ] && PATH="$PGBIN:$PATH"
tmp="$(mktemp -d)"
trap 'pg_ctl -D "$tmp/db" -m immediate stop >/dev/null 2>&1 || true; rm -rf "$tmp"' EXIT
initdb -D "$tmp/db" -U postgres -A trust >/dev/null
pg_ctl -D "$tmp/db" -o "-k $tmp -c listen_addresses=''" -l "$tmp/log" -w start >/dev/null
sql() { psql -h "$tmp" -U postgres -v ON_ERROR_STOP=1 -q "$@"; }
sql -f "$here/setup.sql"
sql -f "$here/../00_check.sql" >/dev/null
sql -f "$here/open_before.sql"
for round in first again-after-undo; do
  sql -f "$here/../01_players_and_donations.sql" -f "$here/after_01.sql"
  sql -f "$here/../02_server_only_tables.sql" -f "$here/after_02.sql"
  sql -f "$here/../04_wallets.sql" -f "$here/after_04.sql"
  sql -f "$here/../05_finish_wallets.sql" -f "$here/after_05.sql" >/dev/null
  sql -f "$here/../04_undo.sql"
  sql -f "$here/../02_undo.sql" -f "$here/../01_undo.sql" -f "$here/open_before.sql"
  echo "ok: $round"
done
# Adds only new things, so there is nothing to undo.
sql -f "$here/../06_question_reports.sql" -f "$here/after_06.sql"
echo "ok: question reports"
# The bank needs wallets, which the last round undid.
sql -f "$here/../04_wallets.sql" -f "$here/../05_finish_wallets.sql" >/dev/null
sql -f "$here/../07_question_bank.sql" -f "$here/after_07.sql"
echo "ok: question bank"
sql -f "$here/../08_daily_challenge.sql" -f "$here/after_08.sql"
echo "ok: daily challenge"
sql -f "$here/../09_daily_streak.sql" -f "$here/after_09.sql"
echo "ok: daily streak"
sql -f "$here/../10_friends.sql" -f "$here/after_10.sql"
echo "ok: friends"
sql -f "$here/../11_ranks.sql" -f "$here/after_11.sql"
echo "ok: ranks"
sql -f "$here/../12_saved_duels.sql" -f "$here/after_12.sql"
echo "ok: saved duels"
sql -f "$here/../13_known_answers.sql" -f "$here/after_07.sql" -f "$here/after_13.sql"
echo "ok: known answers"
sql -f "$here/../14_question_levels.sql" -f "$here/after_07.sql" -f "$here/after_13.sql" -f "$here/after_14.sql"
echo "ok: question levels"
sql -f "$here/../15_feedback.sql" -f "$here/after_15.sql"
echo "ok: feedback"
sql -f "$here/../16_link_taps.sql" -f "$here/after_16.sql"
echo "ok: link taps"
sql -f "$here/names.sql"
echo "ok: names"
