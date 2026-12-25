#!/usr/bin/env python3
"""Save the player tables and the question bank to a file, or put them back from one.

    python3 backup.py save    players.json.gz
    python3 backup.py restore players.json.gz

Needs SUPABASE_URL and SUPABASE_SECRET_KEY. Restoring overwrites the rows that
are in the file and leaves newer ones alone. The file holds player names, IDs
and payment references, so never put it in the repository, which is public.

Which player had which saved question isn't included: after a restore, players
may see some questions again. Sign-ins and notification addresses aren't included: both come back when a
player next opens the app, because balances are stored under their Google or
Apple ID.
"""

import gzip
import json
import os
import sys
import urllib.error
import urllib.request

# (table, column that identifies a row). Wallets come first because the
# leaderboard copies them.
TABLES = [("player_wallets", "google_id"), ("leaderboard", "google_id"), ("donations", "upi_txn_id"),
          ("bank_questions", "topic,question"), ("bank_wordings", "wording")]
PAGE = 1000


def call(method, path, body=None, prefer=""):
    key = os.environ["SUPABASE_SECRET_KEY"]
    request = urllib.request.Request(
        f"{os.environ['SUPABASE_URL']}/rest/v1/{path}",
        data=None if body is None else json.dumps(body).encode(),
        method=method,
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json", "Prefer": prefer},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        text = response.read()
    return json.loads(text) if text else None


def read_table(table, key):
    rows = []
    while True:
        page = call("GET", f"{table}?select=*&order={key}&limit={PAGE}&offset={len(rows)}")
        rows += page
        if len(page) < PAGE:
            return rows


def save(path):
    data = {table: read_table(table, key) for table, key in TABLES}
    if not data["leaderboard"]:
        sys.exit("The leaderboard came back empty, so this would be a useless backup.")
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(data, fh)
    print("Saved", ", ".join(f"{len(rows)} {table}" for table, rows in data.items()))


def restore(path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    for table, key in TABLES:
        rows = data.get(table, [])  # older backups have no question bank
        for row in rows:
            row.pop("id", None)  # donation and question numbers are handed out by the database
        for start in range(0, len(rows), PAGE):
            call("POST", f"{table}?on_conflict={key}", rows[start:start + PAGE],
                 "resolution=merge-duplicates,return=minimal")
        print(f"Restored {len(rows)} {table}")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("save", "restore"):
        sys.exit(__doc__)
    try:
        {"save": save, "restore": restore}[sys.argv[1]](sys.argv[2])
    except urllib.error.HTTPError as error:
        # The reply can quote player data, and this runs in public logs.
        sys.exit(f"Supabase answered {error.code} for {error.url.split('?')[0]}")
