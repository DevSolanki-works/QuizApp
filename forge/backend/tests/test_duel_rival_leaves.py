"""Duels when the other player goes away before the game or on the results."""

import time

import pytest

from app.core import state
from app.models.quiz import GameStatus
from app.routers import websocket as ws
from app.services import profiles
from app.services.duels import QueueEntry, create_duel_room
from app.services.quick_picks import _load_bank, question_id
from tests.test_game_rooms import answer, until
from tests.test_lobby_and_rematch import LOST_CONNECTION, _fast, end, until_error  # noqa: F401


@pytest.fixture(autouse=True)
def _fast_duels(monkeypatch):
    monkeypatch.setattr(ws, "DUEL_VS_SECONDS", 0.05)
    monkeypatch.setattr(ws, "DUEL_RIVAL_GRACE_SECONDS", 0.4)
    monkeypatch.setattr(ws, "DUEL_RIVAL_POLL_SECONDS", 0.02)
    # The confirm pause before a duel is a plain argument, so shorten it here.
    start = ws._start_duel_game
    monkeypatch.setattr(ws, "_start_duel_game", lambda code, delay: start(code, 0.3))


@pytest.fixture
def duel(client):
    """A matched pair, and a way to connect each of them."""
    room = create_duel_room(
        QueueEntry("Ana", "a", 0, "1.1.1.1", None), QueueEntry("Ben", "b", 0, "2.2.2.2", None)
    )

    def join(name):
        return client.websocket_connect(
            f"/ws/{room.code}/{name}?user_id={name[0].lower()}&proto=2"
        ).__enter__()

    return room, join


def pick(sock, room, index=0):
    sock.send_json({"action": "pick_topic", "topic": room.duel_topic_options[index]})


def coins(name):
    return profiles.get_profile(name)["coins"]


def to_the_results(duel):
    room, join = duel
    ana, ben = join("Ana"), join("Ben")
    for sock in (ana, ben):
        until(sock, "DUEL_TOPIC_PICK")
    for sock in (ana, ben):
        pick(sock, room)
    for i in range(20):
        for sock in (ana, ben):
            until(sock, "QUESTION")
        # Ana wins, so there is no sudden death
        right = room.questions[room.current_q_index].correct_index
        ana.send_json({"action": "answer", "choice": right, "time_ms": 500})
        ben.send_json({"action": "answer", "choice": (right + 1) % 4, "time_ms": 500})
        if i == len(room.questions) - 1:
            break
    until(ana, "GAME_OVER")
    until(ben, "GAME_OVER")
    return room, ana, ben


def assert_called_off(sock, room):
    error = until_error(sock)
    assert "rival left" in error["message"] and error["closed"] is True
    assert room.code not in state.rooms
    assert coins("a") == coins("b") == 200
    end(sock)


def test_leaving_during_the_topic_pick_tells_the_other_at_once(duel):
    room, join = duel
    ana, ben = join("Ana"), join("Ben")
    until(ana, "DUEL_TOPIC_PICK")
    pick(ana, room)
    began = time.time()
    end(ben)
    assert_called_off(ana, room)
    assert time.time() - began < 0.35  # not the lost-connection wait


def test_a_lost_connection_during_the_topic_pick_gets_time_to_return(duel):
    room, join = duel
    ana, ben = join("Ana"), join("Ben")
    until(ben, "DUEL_TOPIC_PICK")
    pick(ana, room)
    until(ben, "DUEL_PICKS_UPDATE")
    end(ben, LOST_CONNECTION)
    time.sleep(0.1)
    ben = join("Ben")
    assert len(until(ben, "DUEL_TOPIC_PICK")["options"]) == 3
    assert list(until(ben, "DUEL_PICKS_UPDATE")["picks"]) == ["Ana"]
    time.sleep(0.5)  # the first drop's timer must not end the duel now
    pick(ben, room)
    until(ana, "QUESTION")
    end(ana), end(ben)


def test_a_lost_connection_that_never_returns_calls_the_duel_off(duel):
    room, join = duel
    ana, ben = join("Ana"), join("Ben")
    until(ana, "DUEL_TOPIC_PICK")
    end(ben, LOST_CONNECTION)
    assert_called_off(ana, room)


def test_a_rival_who_never_connects_calls_the_duel_off(duel):
    room, join = duel
    assert_called_off(join("Ana"), room)


@pytest.mark.parametrize("code", [1000, LOST_CONNECTION])
def test_going_away_after_both_picked_never_starts_or_charges(duel, code):
    room, join = duel
    ana, ben = join("Ana"), join("Ben")
    until(ana, "DUEL_TOPIC_PICK")
    pick(ana, room), pick(ben, room)
    until(ana, "DUEL_TOPIC_RESOLVED")
    end(ben, code)
    assert_called_off(ana, room)
    time.sleep(0.4)
    assert room.status == GameStatus.WAITING
    assert coins("a") == coins("b") == 200


def test_a_short_drop_after_both_picked_only_delays_the_start(duel):
    room, join = duel
    ana, ben = join("Ana"), join("Ben")
    until(ana, "DUEL_TOPIC_PICK")
    pick(ana, room), pick(ben, room)
    until(ana, "DUEL_TOPIC_RESOLVED")
    end(ben, LOST_CONNECTION)
    time.sleep(0.32)
    assert room.status == GameStatus.WAITING
    ben = join("Ben")
    until(ana, "QUESTION"), until(ben, "QUESTION")
    assert coins("a") == coins("b") == 175
    end(ana), end(ben)


def test_leaving_the_results_after_a_rematch_was_asked_for(duel):
    room, ana, ben = to_the_results(duel)
    ana.send_json({"action": "duel_rematch"})
    until(ben, "DUEL_REMATCH_UPDATE")
    end(ben)
    assert "rival left" in until_error(ana)["message"]  # what released apps show
    until(ana, "DUEL_RIVAL_LEFT")
    end(ana)


@pytest.mark.parametrize("code", [1000, LOST_CONNECTION])
def test_asking_for_a_rematch_after_the_rival_left(duel, code):
    room, ana, ben = to_the_results(duel)
    end(ben, code)
    until(ana, "DUEL_RIVAL_LEFT")
    ana.send_json({"action": "duel_rematch"})
    assert "rival left" in until_error(ana)["message"]
    until(ana, "DUEL_RIVAL_LEFT")
    assert room.duel_rematch_votes == set()
    end(ana)


def test_a_rematch_still_works_and_can_be_called_off_too(duel):
    room, ana, ben = to_the_results(duel)
    paid = coins("a"), coins("b")
    ana.send_json({"action": "duel_rematch"})
    ben.send_json({"action": "duel_rematch"})
    until(ana, "DUEL_TOPIC_PICK"), until(ben, "DUEL_TOPIC_PICK")
    end(ana)
    assert "rival left" in until_error(ben)["message"]
    assert (coins("a"), coins("b")) == paid
    end(ben)


def test_winning_by_forfeit_says_there_is_no_rematch(duel, monkeypatch):
    check = ws._duel_forfeit_check
    monkeypatch.setattr(ws, "_duel_forfeit_check", lambda code, name: check(code, name, 0.1))
    room, join = duel
    ana, ben = join("Ana"), join("Ben")
    until(ana, "DUEL_TOPIC_PICK")
    pick(ana, room), pick(ben, room)
    until(ana, "QUESTION")
    end(ben)
    assert until(ana, "GAME_OVER")["is_forfeit"] is True
    until(ana, "DUEL_RIVAL_LEFT")
    end(ana)


def test_a_practice_duel_is_not_called_off(client):
    with client.websocket_connect("/ws/duel/queue?user_id=u1&name=Ana") as queue:
        until(queue, "QUEUE_STATUS")
        queue.send_json({"action": "request_bot"})
        code = until(queue, "MATCH_FOUND")["room_code"]
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=u1") as sock:
        until(sock, "DUEL_TOPIC_PICK")
        time.sleep(0.5)
        pick(sock, state.rooms[code])
        until(sock, "QUESTION")
        answer(sock)


@pytest.mark.parametrize("how, code", [("lost", 1006), ("closed", 1005), ("closed_1000", 1000)])
def test_the_real_server_tells_leaving_from_a_lost_connection(how, code):
    """The test client can't show this: it depends on how uvicorn reports a close."""
    import asyncio
    import socket

    import uvicorn
    import websockets

    seen = []

    async def app(scope, receive, send):
        sock = ws.WebSocket(scope, receive, send)
        await sock.accept()
        try:
            await ws._receive_text(sock)
        except ws.WebSocketDisconnect as exc:
            seen.append(exc.code)

    async def run():
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="off"))
            serving = asyncio.create_task(server.serve(sockets=[listener]))
            while not server.started:
                await asyncio.sleep(0.01)
            port = listener.getsockname()[1]
            async with websockets.connect(f"ws://127.0.0.1:{port}/", proxy=None) as conn:
                if how == "lost":
                    conn.transport.abort()
                elif how == "closed":  # what the app's ws.close() sends: a close with no code
                    conn.transport.write(bytes([0x88, 0x80, 1, 2, 3, 4]))
                else:
                    await conn.close(1000)
                for _ in range(100):
                    if seen:
                        break
                    await asyncio.sleep(0.02)
            server.should_exit = True
            await serving

    asyncio.run(run())
    assert seen == [code]


def test_a_duel_avoids_questions_the_apps_have_shown(duel):
    room, join = duel
    room.duel_topic_options = ["Cricket"]
    ids = [question_id(row["question"]) for row in _load_bank()["Cricket"]]
    lists = {"Ana": ids[:30], "Ben": ids[30:60]}
    socks = [join(name) for name in lists]
    for sock, seen in zip(socks, lists.values()):
        until(sock, "DUEL_TOPIC_PICK")
        sock.send_json({"action": "pick_topic", "topic": "Cricket", "seen": seen})
    until(socks[0], "QUESTION")
    drawn = {question_id(q.question) for q in room.questions + room.duel_reserves}
    assert len(drawn) == 13 and not drawn & set(ids[:60])
    for sock in socks:
        end(sock)
