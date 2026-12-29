"""The daily challenge: same questions for everyone, one try, coins per right answer."""

import time
from datetime import datetime

import pytest

from app.core import state
from app.core.config import settings
from app.routers import http
from app.routers import websocket as ws
from app.services import daily, profiles
from app.services.identity import create_play_ticket
from tests.test_game_rooms import until


@pytest.fixture(autouse=True)
def _tickets(monkeypatch):
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", "a-test-secret-that-is-at-least-32-characters")
    monkeypatch.setattr(ws, "ANSWER_REVEAL_SECONDS", 0.01)


def make_daily(client, name="Ana", user_id=None):
    code = client.post("/rooms/create", json={"host_name": name, "daily": True}).json()["room_code"]
    account = f"?user_id={user_id}&ticket={create_play_ticket(user_id)['ticket']}" if user_id else ""
    return code, f"/ws/{code}/{name}{account}"


def play(client, name="Ana", user_id=None, right=10):
    """Play the whole challenge, answering the first `right` questions correctly."""
    code, url = make_daily(client, name, user_id)
    asked = []
    with client.websocket_connect(url) as sock:
        sock.send_json({"action": "start_game"})
        for i in range(10):
            asked.append(until(sock, "QUESTION")["text"])
            correct = state.rooms[code].questions[i].correct_index
            choice = correct if i < right else (correct + 1) % 4
            sock.send_json({"action": "answer", "choice": choice, "time_ms": 1000})
        return asked, until(sock, "GAME_OVER")


def test_everyone_gets_the_same_ten_questions(client):
    ana, _ = play(client, "Ana", "ana")
    ben, _ = play(client, "Ben", "ben")
    assert ana == ben and len(set(ana)) == 10


def test_right_answers_pay_and_make_the_board(client):
    play(client, "Ana", "ana", right=3)
    _, over = play(client, "Ben", "ben", right=8)
    assert over["economy"]["Ben"]["coins_delta"] == 16
    assert profiles.get_profile("ben")["coins"] == 216
    assert (over["daily"]["players"], over["daily"]["mine"]["rank"], over["daily"]["mine"]["correct"]) == (2, 1, 8)
    seen = client.get("/daily", params={"user_id": "ana"}).json()
    assert seen["mine"]["rank"] == 2 and [row["you"] for row in seen["top"]] == [False, True]
    assert 0 < seen["seconds_left"] <= 86400


def refused(client, user_id="ana"):
    _, url = make_daily(client, "Ana", user_id)
    with client.websocket_connect(url) as sock:
        sock.send_json({"action": "start_game"})
        while (msg := sock.receive_json())["type"] != "ERROR":
            assert msg["type"] != "QUESTION"
        return msg["data"]["message"]


def test_a_second_try_is_refused(client):
    play(client, "Ana", "ana")
    state.rooms.clear()
    assert "already played" in refused(client)


def test_a_second_phone_cannot_play_along(client):
    _, url = make_daily(client, "Ana", "ana")
    with client.websocket_connect(url) as sock:
        sock.send_json({"action": "start_game"})
        until(sock, "QUESTION")
        assert "already played" in refused(client)


def test_leaving_early_saves_what_they_had(client):
    code, url = make_daily(client, "Ana", "ana")
    with client.websocket_connect(url) as sock:
        sock.send_json({"action": "start_game"})
        until(sock, "QUESTION")
        sock.send_json({"action": "answer", "choice": state.rooms[code].questions[0].correct_index, "time_ms": 1000})
        until(sock, "ANSWER_REVEAL")
    time.sleep(0.3)
    assert client.get("/daily", params={"user_id": "ana"}).json()["mine"]["correct"] == 1
    assert profiles.get_profile("ana")["coins"] == 202


def test_a_dropped_player_can_come_back(client):
    _, url = make_daily(client, "Ana", "ana")
    with client.websocket_connect(url) as sock:
        sock.send_json({"action": "start_game"})
        until(sock, "QUESTION")
        sock.close(1001)
    with client.websocket_connect(url) as sock:
        assert until(sock, "QUESTION")["index"] == 0


def test_guests_play_without_a_place_or_coins(client):
    _, over = play(client, "Guest1")
    assert over["economy"] == {} and over["daily"]["mine"] is None and over["daily"]["players"] == 0


def test_an_account_needs_proof(client):
    code, _ = make_daily(client)
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=ana") as sock:
        assert sock.receive_json()["data"]["closed"]


def test_power_ups_are_off(client):
    _, url = make_daily(client, "Ana", "ana")
    with client.websocket_connect(url) as sock:
        sock.send_json({"action": "start_game"})
        until(sock, "QUESTION")
        sock.send_json({"action": "use_powerup", "powerup_id": "fifty_fifty"})
        assert "No power-ups" in sock.receive_json()["data"]["message"]


def test_it_can_be_switched_off(client, monkeypatch):
    monkeypatch.setattr(settings, "DAILY_CHALLENGE", False)
    assert client.get("/daily").status_code == 404
    assert client.post("/rooms/create", json={"host_name": "Ana", "daily": True}).status_code == 404


def on_days(client, monkeypatch, *days, right=1):
    """Play on these days in turn. Returns the last game's results."""
    for day in days:
        monkeypatch.setattr(daily, "_now", lambda day=day: datetime(2027, 1, day, 12, tzinfo=daily._INDIA))
        state.rooms.clear()
        _, over = play(client, "Ana", "ana", right=right)
    return over


def test_days_in_a_row_pay_a_bonus(client, monkeypatch):
    over = on_days(client, monkeypatch, 1, 2)
    assert over["daily"]["streak"] == 2 and over["economy"]["Ana"]["streak_bonus"] == 0
    over = on_days(client, monkeypatch, 3)
    assert over["daily"]["streak"] == 3
    assert (over["economy"]["Ana"]["coins_delta"], over["economy"]["Ana"]["streak_bonus"]) == (2, 25)
    assert profiles.get_profile("ana")["coins"] == over["economy"]["Ana"]["coins"] == 200 + 3 * 2 + 25
    # An ad doubles what the game earned, not the bonus.
    assert profiles.claim_ad_bonus("ana", 500)["coins"] == 200 + 3 * 2 + 25 + 2
    assert on_days(client, monkeypatch, 4)["economy"]["Ana"]["streak_bonus"] == 0


def test_a_missed_day_ends_the_streak(client, monkeypatch):
    assert on_days(client, monkeypatch, 1, 2, 4)["daily"]["streak"] == 1


def test_a_streak_waits_for_todays_game(client, monkeypatch):
    on_days(client, monkeypatch, 1, 2)
    streak_on = lambda day: daily.standing(f"2027-01-0{day}", "ana")["streak"]
    assert (streak_on(3), streak_on(4)) == (2, 0)


def rescue(client, monkeypatch):
    async def owner(authorization, user_id):
        assert user_id == "ana"
    monkeypatch.setattr(http, "require_owner", owner)
    return client.post("/daily/rescue-streak", json={"user_id": "ana"})


def test_one_missed_day_can_be_got_back(client, monkeypatch):
    on_days(client, monkeypatch, 1, 2)
    lost_on = lambda day: daily.standing(f"2027-01-0{day}", "ana")["lost_streak"]
    assert (lost_on(3), lost_on(4), lost_on(5)) == (0, 2, 0)
    monkeypatch.setattr(daily, "_now", lambda: datetime(2027, 1, 4, 12, tzinfo=daily._INDIA))
    back = rescue(client, monkeypatch)
    assert (back.status_code, back.json()["streak"], back.json()["lost_streak"]) == (200, 2, 0)
    assert rescue(client, monkeypatch).status_code == 409
    assert daily.standing("2027-01-05", "ana")["lost_streak"] == 0  # the rescued day isn't a played one
    over = on_days(client, monkeypatch, 4)
    assert (over["daily"]["streak"], over["economy"]["Ana"]["streak_bonus"]) == (3, 25)


def test_a_streak_cannot_be_got_back_after_playing(client, monkeypatch):
    on_days(client, monkeypatch, 1, 2, 4)
    assert rescue(client, monkeypatch).status_code == 409


def test_getting_a_streak_back_needs_the_account(client):
    assert client.post("/daily/rescue-streak", json={"user_id": "ana"}).status_code == 401


def test_ranks_know_only_three_kinds(client, monkeypatch):
    monkeypatch.setattr(settings, "DAILY_CHALLENGE", True)
    assert client.get("/daily/ranks", params={"by": "streak"}).json() == {"top": [], "mine": None}
    assert client.get("/daily/ranks", params={"by": "coins"}).status_code == 422
    monkeypatch.setattr(settings, "DAILY_CHALLENGE", False)
    assert client.get("/daily/ranks", params={"by": "week"}).status_code == 404
