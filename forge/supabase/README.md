# Database rules

SQL to paste into the Supabase SQL editor, in order. Nothing here runs by itself.
`00` to `02` don't change or delete player data; they only change who may do what.
`04` and `05` copy balances to a new table without changing them.

| File | What it does | Run it when |
| --- | --- | --- |
| `00_check.sql` | Read-only. Shows today's rules and which players still need to sign in again. Save the output. | Any time |
| `01_players_and_donations.sql` | Players can write only their own leaderboard row. Donations can only be submitted as pending, and can't be read. | The website change is live. Released apps already work with it. |
| `02_server_only_tables.sql` | Only the server can touch `push_tokens`. | The server is running with `SUPABASE_SECRET_KEY` set. Otherwise notifications can't be set up. |
| `03_drop_challenges.sql` | **Permanent.** Deletes the `challenges` table and its daily cleanup job. | Already run on the live database on 2026-12-24. |
| `04_wallets.sql` | Adds `player_wallets`, where the server keeps the real balances. Apps can't read or change it. The leaderboard row becomes a copy. | **Before** deploying the server with `WALLETS_IN_DATABASE=true`. Changes nothing until then. |
| `05_finish_wallets.sql` | Opens a wallet for everyone else, with the balance they have now. | Right after that deploy. |
| `06_question_reports.sql` | Adds `question_reports`, where the server saves questions players flag as wrong. | Before players get the app version with the report button. Until then the server logs an error and tells the player it was not sent. |
| `07_question_bank.sql` | Adds the question bank: saved AI questions, what players typed for each topic, and who had which question. | **Before** deploying the server with `QUESTION_BANK=true`. Until then the server logs an error and AI writes every quiz. |
| `08_daily_challenge.sql` | Adds the daily challenge: each day's ten questions and players' results. | **Before** deploying the server with `DAILY_CHALLENGE=true`. Until then the app finds no challenge and hides its card. |
| `09_daily_streak.sql` | Counts each player's days in a row on the daily challenge, keeps the missed days they got back with an ad, and lets the server set ended streaks of the older kind to 0. | **Before** deploying a server that calls `daily_save`. Until then daily results can't be saved. |
| `10_friends.sql` | Adds friends: each player's private code, who asked whom, and the friends' board of the daily challenge. | **Before** deploying the server with `FRIENDS=true`. Until then the deploy stops. |
| `11_ranks.sql` | Ranks everyone by the daily challenge (today, this week, days in a row), and gives friends each other's streak, coins and trophies. | **Before** deploying the server that has `/daily/ranks`. Until then the deploy stops. |
| `12_saved_duels.sql` | Keeps finished duels, so that a player who finds nobody waiting can play against someone's earlier game. | **Before** deploying the server with `SAVED_DUELS=true`. Until then the deploy stops. |
| `13_known_answers.sql` | Gives the AI the answers of the saved questions too, so that it doesn't ask the same facts in new words. | Before or after deploying; both work. |
| `14_question_levels.sql` | Gives each saved question a level (easy, medium, hard) and draws only the level asked for. Older questions count as medium. | After `13`, **before** deploying a server that sends `p_level`. Until then that server logs an error and AI writes every quiz. |
| `15_feedback.sql` | Adds `feedback`, where the server saves what players send from Settings. | **Before** deploying the server that has `/feedback`. Until then the deploy stops. |
| `16_link_taps.sql` | Adds `link_taps`: how often each `/get?from=NAME` link is opened, per day. No visitor data. | **Before** deploying the server that has `/link-tap`. Until then the deploy stops at its check. |

`01_undo.sql`, `02_undo.sql` and `04_undo.sql` go back if something breaks.

`tests/run.sh` checks all of this against a throwaway local Postgres.

## Balances

`player_wallets` is the only place balances count. To correct one by hand, edit
it there: numbers typed into `leaderboard` are replaced by the wallet's.

Apps up to Android 1.6.9 and iOS 1.1.3 still write balances to their
`leaderboard` row. The write succeeds, so they keep working, but the database
swaps in the real numbers. Claiming the daily reward is also such a write: the
database checks the date and pays the reward itself.

Still possible with a modified app: collecting an ad reward without watching the
ad. The server limits those to 5 tickets a day and one bonus per finished game.

## Reported questions

To see what players flagged, most reported first, run this in the SQL editor:

```sql
select * from reported_questions;
```

`source` is `bank` for Quick Picks (fix those in
`backend/app/data/quick_picks_questions.json`) or the model that wrote it.

## Feedback

Open the table `feedback` in the Supabase table editor and sort by `created_at`,
or run:

```sql
select * from feedback order by created_at desc;
```

It never says who wrote a message. The app sends one a day, and the server takes 10 a
day from one network and 300 in all, and blanks out email addresses, links and phone numbers.

## Question bank

AI-written questions are saved in `bank_questions` and reused for players who
haven't had them. A reported question is left out from the first report on. To
put it back, or to see how much the bank holds:

```sql
update bank_questions set reported = false where question = '...';
select topic, count(*), count(*) filter (where reported) as pulled from bank_questions group by topic order by 2 desc;
```

If two topics were mixed up, delete the wrong line from `bank_wordings`.

## Backups

`.github/workflows/backup.yml` runs `backup.py` every night and stores the file
in the private bucket `gs://quiz-app-forge-backups`, which keeps 30 days.
GitHub emails the repository owner if a run fails.

To put a backup back (it overwrites the rows in the file):

```
gcloud storage ls gs://quiz-app-forge-backups/
gcloud storage cp gs://quiz-app-forge-backups/<file> .
SUPABASE_URL=https://ffstsbwkianjcjpqvmtv.supabase.co SUPABASE_SECRET_KEY=... \
  python3 backup.py restore <file>
```
