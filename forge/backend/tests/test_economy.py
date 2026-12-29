"""Who can change a balance, by how much, and how often."""

import asyncio
import time

import pytest

from app.core import state
from app.models.quiz import GameMode, GameStatus, Player, PlayMode, Room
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
    sources = [tickets.use_generation("u1")["source"] for _ in range(4)]
    assert sources == ["free", "ticket", "ticket", "ticket"]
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


def test_classic_game_moves_the_pot_and_leaves_each_player_one_ad_bonus(client, signed_in):
    economy = play_classic(client)
    assert (coins("u1"), coins("u2")) == (225, 175)
    assert (economy["Ana"]["coins_delta"], economy["Ben"]["coins_delta"]) == (25, -25)
    assert (economy["Ana"]["is_winner"], economy["Ben"]["is_winner"]) == (True, False)
    # The app asks for the winner's payout, or the loser's entry fee.
    claim = lambda uid, n: client.post("/economy/reward", json={"user_id": uid, "coins_delta": n}).status_code
    assert (claim("u1", economy["Ana"]["payout"]), claim("u1", 50)) == (200, 400)
    assert (claim("u2", 25), claim("u2", 25)) == (200, 400)
    assert (coins("u1"), coins("u2")) == (275, 200)


async def settle(mode, players, left=()):
    """End a paid game. `players` maps a name to (team, score, signed in)."""
    room = Room(code="1234", host="x", play_mode=mode)
    for name, (team, score, signed_in) in players.items():
        uid = name.lower() if signed_in else None
        room.players[name] = Player(name=name, user_id=uid, score=score, left=name in left)
        if team:
            room.teams[name] = team
        if signed_in:
            profiles.charge_entry_fee(uid)
            room.entry_fees[name] = 25.0
    scores = {n: p.score for n, p in room.players.items()}
    economy = await ws._finalize_economy(room, scores, {})
    return {n: (e["coins_delta"], e["is_winner"]) for n, e in economy.items()}


@pytest.mark.parametrize("players, left, expected", [
    pytest.param(
        {"Ana": ("A", 900, True), "Ben": ("B", 600, True), "Cat": ("B", 500, True)}, (),
        {"Ana": (-25, False), "Ben": (13, True), "Cat": (13, True)},
        id="winning team beats the top scorer, in whole coins",
    ),
    pytest.param(
        {"Ana": ("A", 500, True), "Ben": ("B", 300, True), "Cat": ("B", 200, True)}, (),
        {"Ana": (0, False), "Ben": (0, False), "Cat": (0, False)},
        id="a draw refunds everyone",
    ),
    pytest.param(
        {"Ana": ("A", 900, True), "Dan": ("A", 100, True), "Ben": ("B", 100, True)}, ("Dan",),
        {"Ana": (50, True), "Dan": (-25, False), "Ben": (-25, False)},
        id="leaving gives up your share",
    ),
    pytest.param(
        {"Ana": ("A", 900, False), "Dan": ("A", 0, True), "Ben": ("B", 100, True)}, (),
        {"Dan": (25, True), "Ben": (-25, False)},
        id="a guest helps the team win but is not paid",
    ),
    pytest.param(
        {"Ana": ("A", 900, False), "Ben": ("B", 100, True)}, (),
        {"Ben": (0, False)},
        id="a winning team of guests refunds whoever paid",
    ),
])
def test_team_pot_goes_to_the_winning_team(players, left, expected):
    assert asyncio.run(settle(PlayMode.TEAM, players, left)) == expected


def test_only_a_real_win_can_be_doubled():
    asyncio.run(settle(PlayMode.CLASSIC, {"Ana": (None, 5, True), "Ben": (None, 5, True)}))
    with pytest.raises(ValueError):
        profiles.claim_ad_bonus("ana", 25)


def test_nobody_can_switch_team_during_a_game(client):
    code = make_room(client, "Ana")
    with client.websocket_connect(f"/ws/{code}/Ana") as ana:
        ana.send_json({"action": "lock_room"})
        ana.send_json({"action": "set_lobby_mode", "mode": "team"})
        ana.send_json({"action": "join_team", "team_id": "A"})
        ana.send_json({"action": "start_game", "mode": "medium", "play_mode": "team"})
        until(ana, "QUESTION")
        ana.send_json({"action": "join_team", "team_id": "B"})
        answer(ana)
        assert until(ana, "ANSWER_REVEAL")["teams"] == {"Ana": "A"}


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


@pytest.mark.parametrize("right, mode, paid", [
    (0, "easy", 0), (3, "easy", 3), (10, "easy", 10),
    (3, "medium", 4), (10, "medium", 15), (1, "hard", 2), (7, "hard", 14), (10, "hard", 20),
])
def test_solo_pays_for_each_right_answer(right, mode, paid):
    assert profiles.solo_rewards(right, GameMode(mode)) == (paid, 0)


def test_a_solo_game_on_hard_pays_double(client):
    before = profiles.get_profile("u1")["coins"]
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=u1") as a:
        a.send_json({"action": "start_game", "topic": "Science", "mode": "hard"})
        for _ in range(10):
            until(a, "QUESTION")
            room = state.rooms[code]
            a.send_json({"action": "answer", "choice": room.questions[room.current_q_index].correct_index, "time_ms": 1000})
        economy = until(a, "GAME_OVER")["economy"]
    assert economy["Ana"]["coins_delta"] == 20
    assert profiles.get_profile("u1")["coins"] == before + 20
