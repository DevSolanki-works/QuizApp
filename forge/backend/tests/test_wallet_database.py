"""The same balances against a real Postgres and PostgREST, the software Supabase runs.

Skipped unless both are around: put `postgrest` on the PATH or set POSTGREST_BIN,
and set PGBIN if PostgreSQL's server programs aren't on the PATH.
"""

import asyncio
import os
import shutil
import socket
import subprocess
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import httpx
import jwt
import pytest

from app.core.config import settings
from app.models.quiz import Question
from app.routers import friends as friends_router
from app.services import bank, daily, powerups, profiles, reports, saved_duels, tickets
from app.services.quick_picks import get_quick_pick_questions, question_id
from tests.test_economy import play_classic

SQL = Path(__file__).resolve().parents[2] / "supabase"
PGBIN = os.environ.get("PGBIN", "")
POSTGREST = os.environ.get("POSTGREST_BIN") or shutil.which("postgrest")
INITDB = shutil.which("initdb", path=PGBIN or None)
SECRET = "a-test-secret-that-is-at-least-32-characters"

pytestmark = pytest.mark.skipif(not (POSTGREST and INITDB), reason="needs PostgreSQL and PostgREST")


def token(role, sub=""):
    return jwt.encode({"role": role, "sub": f"00000000-0000-0000-0000-00000000000{sub}"}, SECRET, "HS256")


@pytest.fixture(scope="module")
def supabase(tmp_path_factory):
    """A database with every rule applied, behind the REST API. Yields (url, run_sql)."""
    tmp = tmp_path_factory.mktemp("pg")
    # Postgres refuses to run as root.
    as_user = ["runuser", "-u", "postgres", "--"] if os.geteuid() == 0 else []
    if as_user:
        for folder in (tmp, *tmp.parents[:2]):
            folder.chmod(0o777)
    tool = lambda name: os.path.join(os.path.dirname(INITDB), name)
    run = lambda *cmd: subprocess.run([*as_user, *map(str, cmd)], check=True, capture_output=True, text=True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    run(INITDB, "-D", tmp / "db", "-U", "postgres", "-A", "trust")
    run(tool("pg_ctl"), "-D", tmp / "db", "-o", f"-k {tmp} -c listen_addresses=''", "-l", tmp / "log", "-w", "start")
    psql = ["psql", "-h", str(tmp), "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-qtA"]
    sql = lambda text: subprocess.run([*psql, "-c", text], check=True, capture_output=True, text=True).stdout.strip()
    api = None
    try:
        for name in ("tests/setup", "01_players_and_donations", "02_server_only_tables", "04_wallets", "05_finish_wallets",
                     "06_question_reports", "07_question_bank", "08_daily_challenge", "09_daily_streak", "10_friends", "11_ranks", "12_saved_duels",
                     "13_known_answers", "14_question_levels"):
            subprocess.run([*psql, "-f", str(SQL / f"{name}.sql")], check=True, capture_output=True)
        api = subprocess.Popen([POSTGREST], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env={
            "PGRST_DB_URI": f"postgresql://postgres@/postgres?host={tmp}", "PGRST_DB_SCHEMAS": "public",
            "PGRST_DB_ANON_ROLE": "anon", "PGRST_JWT_SECRET": SECRET, "PGRST_SERVER_PORT": str(port),
        })
        url = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                if httpx.get(f"{url}/leaderboard").status_code == 200:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.1)
        yield url, sql
    finally:
        if api:
            api.kill()
        run(tool("pg_ctl"), "-D", tmp / "db", "-m", "immediate", "stop")


@pytest.fixture
def db(supabase, monkeypatch):
    """Point the server at that database, with Ana back at 500 coins, 60 trophies, 3 tickets."""
    url, sql = supabase
    sql("update public.player_wallets set coins = 500, trophies = 60, tickets_today = 3, data = '{}', "
        "last_reward_date = '', reward_day = 0 where google_id = 'ana'")

    def drop_prefix(request):
        request.url = request.url.copy_with(path=request.url.path.removeprefix("/rest/v1"))

    monkeypatch.setattr(settings, "WALLETS_IN_DATABASE", True)
    monkeypatch.setattr(settings, "SUPABASE_URL", url)
    monkeypatch.setattr(settings, "SUPABASE_SECRET_KEY", token("service_role"))
    monkeypatch.setattr(profiles, "_http", httpx.Client(event_hooks={"request": [drop_prefix]}))
    return url, sql


def as_app(url, method, path, **kwargs):
    """What a released app sends: Ana's own session, straight to the database."""
    headers = {"Authorization": f"Bearer {token('authenticated', 'a')}",
               "Prefer": "return=representation,resolution=merge-duplicates"}
    return httpx.request(method, f"{url}/{path}", headers=headers, **kwargs)


def leaderboard(url):
    return httpx.get(f"{url}/leaderboard?google_id=eq.ana").json()[0]


def test_changes_are_saved_and_shown_on_the_leaderboard(db):
    url, _ = db
    assert profiles.apply_delta("ana", coins_delta=30, trophies_delta=-100)["trophies_delta"] == -60
    powerups.buy("ana", "time_freeze")
    assert powerups.get_state("ana")["inventory"]["time_freeze"] == 1
    row = leaderboard(url)
    assert (row["coins"], row["trophies"], row["tickets_today"]) == (520, 0, 3)


def test_simultaneous_changes_all_count(db):
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: profiles.apply_delta("ana", coins_delta=1), range(4)))
    assert profiles.get_profile("ana")["coins"] == 504


def test_a_save_that_landed_but_timed_out_is_not_repeated(db, monkeypatch):
    real, lost = profiles._db, []

    def flaky(method, path, **kwargs):
        result = real(method, path, **kwargs)
        if method == "PATCH" and not lost:
            lost.append(1)
            raise httpx.ReadTimeout("answer lost")
        return result

    monkeypatch.setattr(profiles, "_db", flaky)
    assert profiles.apply_delta("ana", coins_delta=10)["coins"] == 510
    assert profiles.get_profile("ana")["coins"] == 510


def test_unknown_account_reads_as_new_but_cannot_be_changed(db):
    assert profiles.get_profile("nobody")["coins"] == 200
    with pytest.raises(profiles.WalletError):
        profiles.apply_delta("nobody", coins_delta=10)


def test_released_app_cannot_raise_its_balance(db):
    url, _ = db
    r = as_app(url, "POST", "leaderboard?on_conflict=google_id", json={
        "google_id": "ana", "display_name": "Ana", "coins": 99999, "trophies": 999, "tickets_today": 99})
    assert r.status_code == 200
    assert (r.json()[0]["coins"], r.json()[0]["trophies"], r.json()[0]["tickets_today"]) == (500, 60, 3)
    assert as_app(url, "GET", "player_wallets").status_code in (401, 403)
    assert as_app(url, "POST", "rpc/wallet_open", json={"p_google_id": "ana"}).status_code in (401, 403)


def test_released_app_daily_reward_still_pays(db):
    url, _ = db
    today = date.today().isoformat()
    claim = {"google_id": "ana", "display_name": "Ana", "last_reward_date": today, "reward_day": 1,
             "coins": 510, "trophies": 60}
    for _ in range(2):  # the second is a double tap
        r = as_app(url, "POST", "leaderboard?on_conflict=google_id&select=coins,reward_day,last_reward_date", json=claim)
        assert r.json() == [{"coins": 510, "reward_day": 1, "last_reward_date": today}]
    state = tickets.daily_reward_tickets("ana")
    assert (state["ok"], state["granted"], state["tickets_today"]) == (True, 1, 4)
    assert profiles.get_profile("ana")["coins"] == 510


def test_a_whole_game_is_paid_out(db, client):
    url, sql = db
    before = profiles.get_profile("ben")["coins"]
    economy = play_classic(client, "ana", "ben")
    assert (economy["Ana"]["coins"], leaderboard(url)["coins"]) == (525, 525)
    assert profiles.get_profile("ben")["coins"] == before - 25


def test_deleting_an_account_removes_everything(db):
    url, sql = db
    profiles.delete_profile("ben")
    assert sql("select (select count(*) from leaderboard where google_id = 'ben') + "
               "(select count(*) from player_wallets where google_id = 'ben')") == "0"


def test_a_backup_can_be_restored(db, tmp_path):
    url, sql = db
    folder = Path(tmp_path) / "backup.json.gz"
    script = [sys.executable, "-c", f"""
import runpy, sys, urllib.request
real = urllib.request.Request
urllib.request.Request = lambda url, **kw: real(url.replace("/rest/v1", ""), **kw)
sys.argv = ["backup.py", sys.argv[1], {str(folder)!r}]
runpy.run_path({str(SQL / "backup.py")!r}, run_name="__main__")
"""]
    env = {**os.environ, "SUPABASE_URL": url, "SUPABASE_SECRET_KEY": settings.SUPABASE_SECRET_KEY}
    powerups.buy("ana", "time_freeze")
    sql("""select bank_save('ipl', 'ipl|english', '[{"question": "Q?", "options": ["a"], "correct_index": 0, "source": "haiku"}]', '{ana}')""")
    subprocess.run([*script, "save"], check=True, env=env)
    sql("delete from leaderboard; delete from player_wallets; delete from donations; delete from bank_questions; delete from bank_wordings")
    subprocess.run([*script, "restore"], check=True, env=env)
    assert (leaderboard(url)["coins"], leaderboard(url)["trophies"]) == (490, 60)
    assert powerups.get_state("ana")["inventory"]["time_freeze"] == 1
    assert sql("select display_name || amount_inr || status from donations") == "Ana100approved"
    assert sql("select w.wording || q.question from bank_wordings w join bank_questions q using (topic)") == "iplQ?"
    sql("delete from bank_questions; delete from bank_wordings")


def test_the_question_bank_remembers_who_had_what(db, monkeypatch):
    url, sql = db
    call = httpx.AsyncClient

    def without_prefix(**kwargs):
        async def drop(request):
            request.url = request.url.copy_with(path=request.url.path.removeprefix("/rest/v1"))
        return call(event_hooks={"request": [drop]}, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", without_prefix)
    monkeypatch.setattr(settings, "QUESTION_BANK", True)
    written = [Question(question=f"Q{i}?", options=["a", "b", "c", str(i)], correct_index=3, source="haiku") for i in range(10)]

    async def play():
        assert (await bank.draw("IPL", ["ana"], 10, "medium")).topic is None
        await bank.save("IPL", "ipl|english", written, ["ana", "a guest"])
        assert (await bank.draw("ipl quiz", ["ana"], 10, "medium")).questions == []
        await reports.save_report(written[0], "IPL", 1)
        ben = await bank.draw("ipl quiz", ["ben"], 10, "medium")
        assert (await bank.draw("ipl quiz", ["ben"], 10, "hard")).questions == []
        assert sorted(q.question for q in ben.questions) == [f"Q{i}?" for i in range(1, 10)]
        assert all(q.options[q.correct_index] == q.question[1:-1] and q.source == "haiku" for q in ben.questions)
        assert len(ben.known) == 10

    asyncio.run(play())
    profiles.delete_profile("ben")
    assert sql("select string_agg(distinct google_id, ',') from bank_seen") == "ana"


def test_the_daily_challenge_is_kept_and_counts_once(db, monkeypatch):
    url, sql = db
    first = daily.questions("2027-01-01")
    monkeypatch.setattr(daily, "_loaded", None)  # as after a restart
    assert daily.questions("2027-01-01") == first
    assert not {q.question for q in first} & {q.question for q in daily.questions("2027-01-02")}

    assert daily.save_result("2027-01-01", "ana", 5000, 8) == 1
    assert daily.save_result("2027-01-01", "ana", 9000, 10) is None
    assert daily.standing("2027-01-02", "ana")["streak"] == 1
    assert daily.save_result("2027-01-02", "ana", 5000, 8) == 2
    assert daily.standing("2027-01-04", "ana")["streak"] == 0
    assert daily.standing("2027-01-04", "ana")["lost_streak"] == 2
    assert [daily.rescue_streak("2027-01-04", "ana") for _ in range(2)] == [True, False]
    assert daily.standing("2027-01-04", "ana")["streak"] == 2
    found = daily.standing("2027-01-01", "ana")
    assert found["mine"] == {"rank": 1, "score": 5000, "correct": 8}
    assert found["top"] == [{"rank": 1, "name": "Ana", "score": 5000, "correct": 8, "you": True}]
    assert as_app(url, "GET", "daily_challenges").status_code in (401, 403)
    assert as_app(url, "GET", "daily_rescues").status_code in (401, 403)


def test_ended_streaks_of_the_older_kind_are_cleared_once_a_day(db, monkeypatch):
    _, sql = db
    streak = "select daily_streak from public.leaderboard where google_id = 'ana'"
    old = "update public.leaderboard set daily_streak = 9, last_played_date = '2026-01-01' where google_id = 'ana'"
    monkeypatch.setattr(daily, "_streaks_cleared_on", "")
    sql(old)
    daily.clear_ended_streaks()
    assert sql(streak) == "0"
    sql(old)
    daily.clear_ended_streaks()
    assert sql(streak) == "9"


def test_friends_see_each_others_daily_results(db, client, monkeypatch):
    _, sql = db

    async def owner(authorization, user_id):
        assert authorization == user_id  # tests sign in with the account's name

    monkeypatch.setattr(friends_router, "require_owner", owner)
    monkeypatch.setattr(settings, "FRIENDS", True)
    sql("delete from daily_results; insert into leaderboard (google_id, display_name) values ('dia', 'Dia')")
    call = lambda who, path="", **body: client.post(
        f"/friends{path}", json={"user_id": who, **body}, headers={"Authorization": who})

    code = call("ana").json()["code"]
    assert len(code) == 8 and call("ana").json()["code"] == code
    asked = call("dia", "/ask", code=f" {code[:4]} {code[4:]} ".lower()).json()
    assert asked["result"] == "asked" and [p["name"] for p in asked["sent"]] == ["Ana"]
    assert call("dia", "/ask", code="WRONG").json()["result"] == "unknown"

    request = call("ana").json()["requests"][0]
    assert request["name"] == "Dia"
    daily.save_result(daily.today(), "dia", 7000, 9)
    board = call("ana", "/accept", id=request["id"]).json()
    dia = next(p for p in board["players"] if not p["you"])
    assert (dia["name"], dia["today"], dia["week"]) == ("Dia", {"score": 7000, "correct": 9}, {"score": 7000, "days": 1})

    assert dia["streak"] == 1 and {"coins", "trophies"} <= dia.keys()
    ranks = client.get("/daily/ranks", params={"by": "today", "user_id": "dia"}).json()
    assert ranks == {"top": [{"place": 1, "name": "Dia", "value": 7000, "detail": 9, "you": True}],
                     "mine": {"place": 1, "value": 7000, "detail": 9}}
    assert client.get("/daily/ranks", params={"by": "streak"}).json()["top"][0]["value"] == 1

    assert call("ana", "/new-code").json()["code"] != code
    assert len(call("ana", "/remove", id=request["id"]).json()["players"]) == 1
    assert len(call("dia").json()["players"]) == 1


def test_a_saved_duel_becomes_someone_elses_rival(db, monkeypatch):
    _, sql = db
    monkeypatch.setattr(settings, "SAVED_DUELS", True)
    sql("insert into leaderboard (google_id, display_name) values ('eve', 'Eve') on conflict do nothing")
    assert saved_duels.find_rival("eve", "Eve", 0) is None
    questions = get_quick_pick_questions("Cricket", 10)
    answers = [(q.options[q.correct_index], 3000, 125) for q in questions[:9]] + [(None, 0, 0)]
    saved_duels.save("ana", "Ana", str(uuid.uuid4()), "Cricket", [question_id(q.question) for q in questions], answers)

    rival = saved_duels.find_rival("eve", "Eve", 0)
    assert (rival.name, rival.trophies, rival.topic, rival.days, rival.correct) == ("Ana", 60, "Cricket", 0, 9)
    assert [q.question for q in rival.questions] == [q.question for q in questions]
    assert rival.answers == answers
    assert saved_duels.find_rival("ana", "Ana", 0) is None
