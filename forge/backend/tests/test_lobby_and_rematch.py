"""Friends leaving a lobby, the host role moving on, and playing again as a group."""

import time

import pytest
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from app.core import state
from app.models.quiz import GameStatus
from app.routers import websocket as ws
from app.services import profiles
from tests.test_game_rooms import answer, make_room, start, until

LOST_CONNECTION = 1006
NEW = "?proto=2"


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(ws, "LOBBY_DROP_GRACE_SECONDS", 0.2)
    monkeypatch.setattr(ws, "ANSWER_REVEAL_SECONDS", 0.02)
    monkeypatch.setattr(ws, "INTERMISSION_LEADERBOARD_SECONDS", 0.02)
    # The test client cancels the server side right after closing. Give the
    # server a moment to read the close code first, as it would in real life.
    close = WebSocketTestSession.close
    monkeypatch.setattr(
        WebSocketTestSession, "close", lambda self, *a, **k: (close(self, *a, **k), time.sleep(0.03))
    )


def end(sock, code=1000):
    """End a connection opened with __enter__: 1000 is leaving, 1006 a lost network."""
    sock.close(code)
    sock.__exit__(None, None, None)


def until_players(sock, expected):
    for _ in range(20):
        if until(sock, "PLAYER_JOINED")["players"] == expected:
            return
    raise AssertionError(f"never saw {expected}")


def until_error(sock):
    for _ in range(20):
        msg = sock.receive_json()
        if msg["type"] == "ERROR":
            return msg["data"]
    raise AssertionError("no error")


def play_through(*socks):
    """Play the running game to the end; the first question was already read by socks[0]."""
    for i in range(10):
        for s in socks:
            if i or s is not socks[0]:
                until(s, "QUESTION")
        for s in socks:
            answer(s)
    return [until(s, "GAME_OVER") for s in socks]


def test_a_player_who_leaves_disappears_from_the_lobby(client):
    code = make_room(client, "Ana")
    with client.websocket_connect(f"/ws/{code}/Ana") as ana:
        with client.websocket_connect(f"/ws/{code}/Ben"):
            until_players(ana, ["Ana", "Ben"])
        until_players(ana, ["Ana"])


def test_a_dropped_player_keeps_their_seat_for_a_while(client):
    code = make_room(client, "Ana")
    with client.websocket_connect(f"/ws/{code}/Ana") as ana:
        with client.websocket_connect(f"/ws/{code}/Ben") as ben:
            until_players(ana, ["Ana", "Ben"])
            ben.close(LOST_CONNECTION)
        time.sleep(0.1)
        with client.websocket_connect(f"/ws/{code}/Ben") as ben:
            time.sleep(0.3)  # the first drop's timer must not remove them now
            assert list(state.rooms[code].players) == ["Ana", "Ben"]
            ben.close(LOST_CONNECTION)
        until_players(ana, ["Ana"])


def test_the_game_can_start_after_the_host_leaves(client):
    code = make_room(client, "Ana")
    ana = client.websocket_connect(f"/ws/{code}/Ana{NEW}").__enter__()
    with client.websocket_connect(f"/ws/{code}/Old") as old, \
         client.websocket_connect(f"/ws/{code}/Ben{NEW}") as ben:
        assert until(ben, "LOBBY_ROLE")["is_host"] is False
        end(ana)
        assert until(ben, "LOBBY_ROLE") == {"is_host": True, "host": "Ben"}
        # Older apps tag the first name in the list as the host.
        until_players(old, ["Ben", "Old"])
        start(ben)
        until(old, "QUESTION")


def test_older_apps_are_told_when_nobody_can_take_over(client):
    code = make_room(client, "Ana")
    ana = client.websocket_connect(f"/ws/{code}/Ana").__enter__()
    with client.websocket_connect(f"/ws/{code}/Old") as old:
        until(old, "PLAYER_JOINED")
        end(ana)
        assert "host left" in until_error(old)["message"]


def test_a_host_who_lost_connection_gets_the_role_back_even_if_locked(client):
    code = make_room(client, "Ana")
    ana = client.websocket_connect(f"/ws/{code}/Ana?user_id=a").__enter__()
    until(ana, "PLAYER_JOINED")
    with client.websocket_connect(f"/ws/{code}/Ben{NEW}") as ben:
        until(ben, "LOBBY_ROLE")
        ana.send_json({"action": "lock_room"})
        end(ana, LOST_CONNECTION)
        assert until(ben, "LOBBY_ROLE")["is_host"] is True
        with client.websocket_connect(f"/ws/{code}/Ana") as thief:  # not her account
            assert until_error(thief)["closed"] is True
        with client.websocket_connect(f"/ws/{code}/Ana?user_id=a") as ana:
            assert until(ana, "LOBBY_ROLE")["is_host"] is True
            assert until(ben, "LOBBY_ROLE")["is_host"] is False


def test_a_lobby_survives_its_only_player_switching_apps(client):
    code = make_room(client, "Ana")
    with client.websocket_connect(f"/ws/{code}/Ana{NEW}") as ana:
        until(ana, "LOBBY_ROLE")
        ana.close(LOST_CONNECTION)
    time.sleep(0.3)
    with client.websocket_connect(f"/ws/{code}/Ben{NEW}") as ben:
        assert until(ben, "LOBBY_ROLE")["is_host"] is False
        with client.websocket_connect(f"/ws/{code}/Ana{NEW}") as ana:
            assert until(ana, "LOBBY_ROLE")["is_host"] is True


def test_an_abandoned_lobby_closes_at_once(client):
    code = make_room(client, "Ana")
    with client.websocket_connect(f"/ws/{code}/Ana") as ana:
        until(ana, "PLAYER_JOINED")
    time.sleep(0.05)
    assert code not in state.rooms


def test_the_whole_room_can_play_again_and_is_paid_each_time(client):
    code = make_room(client, "Ana")
    a_url, b_url = f"/ws/{code}/Ana?user_id=a&proto=2", f"/ws/{code}/Ben?user_id=b&proto=2"
    with client.websocket_connect(a_url) as ana, client.websocket_connect(b_url) as ben:
        until(ben, "LOBBY_ROLE")
        ana.send_json({"action": "lock_room"})
        start(ana)
        first, _ = play_through(ana, ben)
    total = sum(profiles.get_profile(u)["coins"] for u in "ab")
    time.sleep(0.05)
    assert state.rooms[code].status == GameStatus.FINISHED

    with client.websocket_connect(b_url + "&play_again=1") as ben:
        assert until(ben, "LOBBY_ROLE")["is_host"] is True
        assert client.get(f"/rooms/{code}").json()["connected"] == ["Ben"]
        with client.websocket_connect(f"/ws/{code}/Eve{NEW}&play_again=1") as eve:
            assert "locked" in until_error(eve)["message"]
        with client.websocket_connect(a_url + "&play_again=1") as ana:
            until_players(ana, ["Ben", "Ana"])
            start(ben)
            second, _ = play_through(ben, ana)
    assert first["economy"] and second["economy"].keys() == {"Ana", "Ben"}
    assert sum(profiles.get_profile(u)["coins"] for u in "ab") == total


def test_team_rooms_come_back_as_team_rooms(client):
    code = make_room(client, "Ana")
    with client.websocket_connect(f"/ws/{code}/Ana{NEW}") as ana, \
         client.websocket_connect(f"/ws/{code}/Ben{NEW}") as ben:
        until(ben, "LOBBY_ROLE")
        ana.send_json({"action": "lock_room"})
        ana.send_json({"action": "set_lobby_mode", "mode": "team", "name_a": "Red", "name_b": "Blue"})
        ana.send_json({"action": "join_team", "team_id": "A"})
        ana.send_json({"action": "set_team_info", "topic_a": "Science"})
        ben.send_json({"action": "join_team", "team_id": "B"})
        time.sleep(0.1)
        ana.send_json({"action": "start_game", "mode": "medium", "play_mode": "team"})
        until(ana, "GAME_STARTING")
        picked_at = time.monotonic()
        until(ana, "QUESTION")
        assert time.monotonic() - picked_at > 3  # the app's countdown on the picked topic
        play_through(ana, ben)
    with client.websocket_connect(f"/ws/{code}/Ben{NEW}&play_again=1") as ben:
        lobby = until(ben, "PLAYER_JOINED")
        assert lobby["lobby_mode"] == "team"
        assert lobby["teams"] == {"Ben": "B"}
        assert lobby["team_names"] == {"A": "Red", "B": "Blue"}
        assert lobby["team_topics"] == {"A": "", "B": ""}


def test_someone_who_dropped_still_gets_the_result_after_the_others_moved_on(client):
    code = make_room(client, "Ana")
    with client.websocket_connect(f"/ws/{code}/Ana{NEW}") as ana:
        with client.websocket_connect(f"/ws/{code}/Ben{NEW}") as ben:
            until(ben, "LOBBY_ROLE")
            start(ana)
            until(ben, "QUESTION")
            ben.close(LOST_CONNECTION)
        time.sleep(0.05)
        play_through(ana)
    with client.websocket_connect(f"/ws/{code}/Ana{NEW}&play_again=1") as ana:
        until_players(ana, ["Ana"])
        with client.websocket_connect(f"/ws/{code}/Ben{NEW}") as ben:
            assert "Ben" in until(ben, "GAME_OVER")["final_scores"]
            with pytest.raises(WebSocketDisconnect):
                ben.receive_json()
        assert list(state.rooms[code].players) == ["Ana"]
        with client.websocket_connect(f"/ws/{code}/Ben{NEW}&play_again=1"):
            until_players(ana, ["Ana", "Ben"])


def test_older_apps_can_come_back_by_typing_the_code_again(client):
    code = make_room(client, "Ana")
    with client.websocket_connect(f"/ws/{code}/Ana") as ana, \
         client.websocket_connect(f"/ws/{code}/Ben") as ben:
        until(ben, "PLAYER_JOINED")
        start(ana)
        play_through(ana, ben)
    time.sleep(0.05)
    with client.websocket_connect(f"/ws/{code}/Ben") as ben:
        assert ben.receive_json()["type"] == "PLAYER_JOINED"
        assert state.rooms[code].status == GameStatus.WAITING


def test_the_duel_vs_screen_gets_time_before_the_topic_picker(client, monkeypatch):
    monkeypatch.setattr(ws, "DUEL_VS_SECONDS", 0.4)
    with client.websocket_connect("/ws/duel/queue?user_id=u1&name=Ana") as queue:
        until(queue, "QUEUE_STATUS")
        queue.send_json({"action": "request_bot"})
        code = until(queue, "MATCH_FOUND")["room_code"]
        began = time.time()
        with client.websocket_connect(f"/ws/{code}/Ana?user_id=u1") as sock:
            assert len(until(sock, "DUEL_TOPIC_PICK")["options"]) == 3
            assert time.time() - began >= 0.4


def test_someone_who_left_during_a_failed_start_is_gone_from_the_lobby(client, monkeypatch):
    def slow_charge(user_id):
        time.sleep(0.3)
        if user_id == "a":
            raise profiles.NotEnoughCoins("Insufficient coins.")
        profiles.apply_delta(user_id, coins_delta=-25)

    monkeypatch.setattr(ws, "charge_entry_fee", slow_charge)
    code = make_room(client, "Ana")
    ben = client.websocket_connect(f"/ws/{code}/Ben?user_id=b&proto=2").__enter__()
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=a&proto=2") as ana:
        until_players(ana, ["Ben", "Ana"])
        ana.send_json({"action": "start_game", "topic": "Science", "mode": "medium"})
        time.sleep(0.05)
        end(ben)
        assert "Not enough coins: Ana" in until_error(ana)["message"]
        assert list(state.rooms[code].players) == ["Ana"]
        assert profiles.get_profile("b")["coins"] == 200


def test_a_room_reopens_only_after_everyone_is_paid(client, monkeypatch):
    real_apply = ws.apply_delta

    def slow_apply(*args, **kwargs):
        time.sleep(0.4)
        return real_apply(*args, **kwargs)

    code = make_room(client, "Ana")
    b_url = f"/ws/{code}/Ben?user_id=b"
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=a") as ana:
        with client.websocket_connect(b_url) as ben:
            until(ben, "PLAYER_JOINED")
            start(ana)
            until(ben, "QUESTION")
        monkeypatch.setattr(ws, "apply_delta", slow_apply)
        answer(ana)
        for _ in range(9):
            until(ana, "QUESTION")
            answer(ana)
        while state.rooms[code].status != GameStatus.FINISHED:
            time.sleep(0.01)
        with client.websocket_connect(b_url) as ben:  # types the code again meanwhile
            result = until(ben, "GAME_OVER")
        assert until(ana, "GAME_OVER") == result
        assert result["economy"].keys() == {"Ana", "Ben"}
        assert state.rooms[code].status == GameStatus.FINISHED
