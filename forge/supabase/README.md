# Database rules

SQL to paste into the Supabase SQL editor, in order. Nothing here runs by itself.
`00` to `02` don't change or delete player data; they only change who may do what.

| File | What it does | Run it when |
| --- | --- | --- |
| `00_check.sql` | Read-only. Shows today's rules and which players still need to sign in again. Save the output. | Any time |
| `01_players_and_donations.sql` | Players can write only their own leaderboard row. Donations can only be submitted as pending, and can't be read. | The website change is live. Released apps already work with it. |
| `02_server_only_tables.sql` | Only the server can touch `push_tokens` and `challenges`. | The server is running with `SUPABASE_SECRET_KEY` set. Otherwise challenges and notifications stop working. |
| `03_drop_challenges.sql` | **Permanent.** Deletes the `challenges` table and its daily cleanup job. | The server without Challenge a Friend is live. Run it after `02`, which still names the table. |

`01_undo.sql` and `02_undo.sql` put the old open rules back if something breaks.

`tests/run.sh` checks all of this against a throwaway local Postgres.

A player's own balance is still sent by their own app, so these rules stop people
changing *other* players' coins, not inflating their own.
