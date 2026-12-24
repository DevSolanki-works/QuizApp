"""Who can change a balance, by how much, and how often."""

import time

import pytest

from app.core import state
from app.models.quiz import GameStatus
from app.routers import http, websocket as ws
from app.services import lucky_draw, powerups, profiles, tickets
from tests.test_game_rooms import answer, make_room, start, until


@pytest.fixture
def signed_in(monkeypatch):
    """Let every request through as the owner of the account it names."""

    async def owner(authorization, user_id):
        return None

    monkeypatch.setattr(http, "require_owner", owner)


def coins(user_id="u1"):
    return profiles.get_profile(user_id)["coins"]


def set_profile(user_id="u1", **values):
    profiles.update(user_id, lambda p: p.update(values))


def test_numbers_sent_by_the_app_are_ignored(client, signed_in):
    r = client.post("/economy/sync", json={"user_id": "u1", "coins": 99999, "trophies": 999})
    assert r.json() == {"coins": 200.0, "trophies": 50}
    r = client.post("/tickets/sync", json={"user_id": "u1", "tickets_today": 99})
    assert r.json()["tickets_today"] == 3


def test_ad_bonus_needs_a_game_is_capped_and_pays_once(client, signed_in):
    def claim(amount):
        return client.post("/economy/reward", json={"user_id": "u1", "coins_delta": amount})

    assert claim(1000).status_code == 400
    profiles.apply_delta("u1", coins_delta=10, ad_bonus=10)
    assert claim(-5).status_code == 400
    assert claim(1000).json()["coins"] == 220
    assert claim(10).status_code == 400
    assert coins() == 220


def test_ad_bonus_expires(monkeypatch):
    profiles.apply_delta("u1", ad_bonus=25)
    later = time.time() + profiles.AD_BONUS_TTL_SECONDS + 1
    monkeypatch.setattr(profiles.time, "time", lambda: later)
    with pytest.raises(ValueError):
        profiles.claim_ad_bonus("u1", 25)


def test_tutorial_reward_pays_once_with_its_ticket(client, signed_in):
    body = {"user_id": "u1"}
    assert client.post("/tutorial/claim-reward", json=body).json()["ok"] is True
    assert client.post("/tutorial/claim-reward", json=body).json()["already_claimed"] is True
    assert (coins(), tickets.get_tickets("u1")["tickets_today"]) == (220, 4)


def test_purchases_check_the_balance(client, signed_in):
    set_profile(coins=30.0)
    buy = {"user_id": "u1", "powerup_id": "fifty_fifty"}
    assert client.post("/powerups/buy", json=buy).json()["inventory"]["fifty_fifty"] == 1
    r = client.post("/tickets/buy", json={"user_id": "u1", "num_tickets": 1})
    assert (r.status_code, r.json()["detail"]) == (400, "Insufficient coins.")
    assert client.post("/tickets/buy", json={"user_id": "u1", "num_tickets": -1}).status_code == 400
    assert coins() == 15
    assert powerups.consume("u1", "fifty_fifty") is True
    assert powerups.consume("u1", "fifty_fifty") is False


def test_daily_limits(client, signed_in):
    body = {"user_id": "u1"}
    ads = [client.post("/tickets/ad-grant", json=body).status_code for _ in range(6)]
    assert ads == [200] * 5 + [400]
    bonus = [client.post("/tickets/bonus-generation-grant", json=body).status_code for _ in range(6)]
    assert bonus == [200] * 5 + [400]
    lucky_draw.spin("u1")
    with pytest.raises(lucky_draw.LuckyDrawError):
        lucky_draw.spin("u1")


def test_free_games_run_out_then_tickets_are_used():
    sources = [tickets.use_generation("u1")["source"] for _ in range(5)]
    assert sources == ["free", "free", "ticket", "ticket", "ticket"]
    with pytest.raises(tickets.TicketError):
        tickets.use_generation("u1")
    tickets.refund_generation("u1", "ticket")
    assert tickets.get_tickets("u1")["tickets_today"] == 1


def test_database_trouble_is_reported_not_swallowed(client, signed_in, monkeypatch):
    def down(*_):
        raise profiles.WalletError("Please try again.")

    monkeypatch.setattr(profiles, "update", down)
    r = client.post("/powerups/buy", json={"user_id": "u1", "powerup_id": "fifty_fifty"})
    assert (r.status_code, r.json()["detail"]) == (503, "Please try again.")


def play_classic(client, ana="u1", ben="u2"):
    """Play a one-question game that Ana wins against Ben."""
    code = make_room(client, "Ana")
    with client.websocket_connect(f"/ws/{code}/Ana?user_id={ana}") as a:
        with client.websocket_connect(f"/ws/{code}/Ben?user_id={ben}") as b:
            start(a)
            room = state.rooms[code]
            room.questions = room.questions[:1]
            right = room.questions[0].correct_index
            until(b, "QUESTION")
            answer(a, right)
            answer(b, (right + 1) % 4)
            return until(a, "GAME_OVER")["economy"]


def test_classic_game_moves_the_pot_and_leaves_the_loser_an_ad_refund(client, signed_in):
    economy = play_classic(client)
    assert (coins("u1"), coins("u2")) == (225, 175)
    assert (economy["Ana"]["coins_delta"], economy["Ben"]["coins_delta"]) == (25, -25)
    claim = lambda uid: client.post("/economy/reward", json={"user_id": uid, "coins_delta": 25}).status_code
    assert (claim("u1"), claim("u2"), claim("u2")) == (400, 200, 400)
    assert coins("u2") == 200


def test_nobody_is_charged_when_one_player_cannot_pay(client):
    set_profile("u2", coins=10.0)
    code = make_room(client, "Ana")
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=u1") as a:
        with client.websocket_connect(f"/ws/{code}/Ben?user_id=u2") as b:
            until(a, "PLAYER_JOINED")  # Ana herself
            until(a, "PLAYER_JOINED")
            a.send_json({"action": "start_game", "topic": "Science", "mode": "medium"})
            while (msg := a.receive_json())["type"] != "ERROR":
                pass
            assert msg["data"]["message"] == "Not enough coins: Ben"
            assert state.rooms[code].status == GameStatus.WAITING
    assert (coins("u1"), coins("u2")) == (200, 10)


def test_powerup_is_spent_in_a_game(client):
    set_profile(powerups={"fifty_fifty": 1})
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=u1") as a:
        start(a)
        a.send_json({"action": "use_powerup", "powerup_id": "fifty_fifty"})
        assert len(until(a, "POWERUP_5050")["remove"]) == 2
    assert powerups.get_state("u1")["inventory"]["fifty_fifty"] == 0
