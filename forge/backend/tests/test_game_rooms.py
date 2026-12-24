"""Room, reconnect and scoring behaviour over real WebSocket connections."""

import time

import pytest
from starlette.websockets import WebSocketDisconnect

from app.core import state
from app.models.quiz import PlayMode, Player, Room
from app.routers import websocket as ws
from app.services import duels, profiles


def make_room(client, host, mode="classic"):
    r = client.post("/rooms/create", json={"host_name": host, "play_mode": mode})
    assert r.status_code == 200
    return r.json()["room_code"]


def until(sock, kind):
    """Read messages until one of type `kind` arrives, and return its data."""
    for _ in range(60):
        msg = sock.receive_json()
        if msg["type"] == kind:
            return msg["data"]
        assert msg["type"] != "ERROR", msg
    raise AssertionError(f"never received {kind}")


def start(sock, topic="Science"):
    sock.send_json({"action": "start_game", "topic": topic, "mode": "medium"})
    return until(sock, "QUESTION")


def answer(sock, choice=0):
    sock.send_json({"action": "answer", "choice": choice, "time_ms": 1000})


def test_dropped_connection_can_rejoin_while_server_still_holds_old_socket(client):
    code = make_room(client, "Ana", "solo")
    url = f"/ws/{code}/Ana?user_id=u1"
    with client.websocket_connect(url) as old:
        start(old)
        with client.websocket_connect(url) as new:
            assert until(new, "QUESTION")["index"] == 0
            # The old socket going away must not knock the new one offline.
            with pytest.raises(WebSocketDisconnect):
                for _ in range(10):
                    old.receive_json()
            time.sleep(0.1)
            assert state.rooms[code].players["Ana"].websocket is not None
            answer(new)
            until(new, "ANSWER_REVEAL")


def test_guest_cannot_kick_someone_with_the_same_name_from_a_lobby(client):
    code = make_room(client, "Player")
    with client.websocket_connect(f"/ws/{code}/Player"):
        with client.websocket_connect(f"/ws/{code}/Player") as second:
            msg = second.receive_json()
            assert msg["type"] == "ERROR"
            assert "taken" in msg["data"]["message"]


def test_different_account_cannot_take_over_a_seat(client):
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=u1") as sock:
        start(sock)
        with client.websocket_connect(f"/ws/{code}/Ana?user_id=other") as thief:
            assert thief.receive_json()["type"] == "ERROR"


def test_round_waits_for_a_connected_player_after_someone_who_answered_leaves(client):
    code = make_room(client, "A")
    with client.websocket_connect(f"/ws/{code}/A") as a, \
         client.websocket_connect(f"/ws/{code}/C") as c:
        with client.websocket_connect(f"/ws/{code}/B") as b:
            until(b, "PLAYER_JOINED")
            start(a)
            answer(b)
            answer(a)
            time.sleep(0.1)
        time.sleep(0.3)
        room = state.rooms[code]
        assert room.phase.value == "question", "C was cut off mid-question"
        answer(c)
        until(c, "ANSWER_REVEAL")


def test_player_back_after_the_game_ended_still_gets_the_result(client, monkeypatch):
    monkeypatch.setattr(ws, "ANSWER_REVEAL_SECONDS", 0.05)
    code = make_room(client, "Ana", "solo")
    url = f"/ws/{code}/Ana?user_id=u1"
    with client.websocket_connect(url) as sock:
        start(sock)
        for i in range(10):
            if i:
                until(sock, "QUESTION")
            answer(sock)
        until(sock, "GAME_OVER")
    with client.websocket_connect(url) as again:
        assert until(again, "GAME_OVER")["total_questions"] == 10


def test_long_account_names_can_play(client):
    name = "Christopher Montgomery-Smith"
    code = make_room(client, name, "solo")
    with client.websocket_connect(f"/ws/{code}/{name}") as sock:
        start(sock)
        assert list(state.rooms[code].players) == [name]


def test_rooms_cannot_be_deleted_by_strangers(client):
    code = make_room(client, "A")
    assert client.delete(f"/rooms/{code}").status_code in (404, 405)
    assert code in state.rooms


def _finished_room(mode=PlayMode.CLASSIC):
    room = Room(code="TEST", host="A", play_mode=mode)
    for n in ("A", "B"):
        room.players[n] = Player(name=n, user_id=f"id-{n}")
        room.entry_fees[n] = 25.0
    return room


def test_rematch_restores_power_up_allowance():
    room = _finished_room(PlayMode.DUEL)
    room.duel_powerups_used = {"A": ["time_freeze", "fifty_fifty"]}
    ws._reset_room_for_rematch(room)
    assert room.duel_powerups_used == {}


def test_players_with_the_same_name_are_not_matched():
    a = duels.QueueEntry("Player", "1", 50, "1.1.1.1", None)
    duels.add_to_queue(duels.QueueEntry("Player", "2", 50, "2.2.2.2", None))
    assert duels.find_match(a) is None
    duels.add_to_queue(duels.QueueEntry("Sam", "3", 50, "3.3.3.3", None))
    assert duels.find_match(a).name == "Sam"


def test_a_generation_that_times_out_costs_the_host_nothing(client, monkeypatch):
    import asyncio

    from app.services import tickets

    async def never(topic):
        await asyncio.sleep(5)

    monkeypatch.setattr(ws, "generate_questions", never)
    monkeypatch.setattr(ws, "GENERATION_TIMEOUT_SECONDS", 0.05)
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=u1") as sock:
        sock.send_json({"action": "start_game", "topic": "Volcanoes", "mode": "medium"})
        while (msg := sock.receive_json())["type"] != "ERROR":
            assert msg["type"] != "QUESTION"
        assert "Try again" in msg["data"]["message"]
    assert tickets.get_or_reset_tickets("u1")["free_generations_used_today"] == 0


def test_a_slash_in_the_name_does_not_block_joining(client):
    code = make_room(client, "A/B", "solo")
    with client.websocket_connect(f"/ws/{code}/A%2FB") as sock:
        start(sock)


def test_duel_queue_is_not_mistaken_for_a_room(client):
    with client.websocket_connect("/ws/duel/queue?user_id=u1&name=Ana") as sock:
        assert sock.receive_json()["type"] == "QUEUE_STATUS"


def test_lobby_always_sends_both_team_topics(client):
    code = make_room(client, "A")
    with client.websocket_connect(f"/ws/{code}/A") as sock:
        until(sock, "PLAYER_JOINED")
        sock.send_json({"action": "lock_room"})
        assert until(sock, "PLAYER_JOINED")["team_topics"] == {"A": "", "B": ""}


def test_released_apps_get_a_clean_not_found_for_removed_challenges(client):
    # Android 1.6.9 / iOS 1.1.3 stop polling a challenge only if the body says "not found".
    for r in (client.get("/challenges/ABCDE"), client.post("/challenges/create", json={})):
        assert r.status_code == 404
        assert "not found" in r.text.lower()
