"""Answers given just before time runs out, on a connection that hangs or drops."""

import time

import pytest

from app.core import state
from app.routers import websocket as ws
from tests import test_game_rooms
from tests.test_game_rooms import start, until


@pytest.fixture(autouse=True)
def _short_rounds(monkeypatch):
    monkeypatch.setattr(ws, "ROUND_GRACE_SECONDS", 0.3)
    monkeypatch.setattr(ws, "SLOW_NETWORK_SECONDS", 2)


def make_room(*args):
    code = test_game_rooms.make_room(*args)
    state.rooms[code].time_limit_ms = 1000
    return code


def right_choice(code):
    room = state.rooms[code]
    return room.questions[room.current_q_index].correct_index


def send_answer(sock, choice, index, time_ms=900):
    sock.send_json({"action": "answer", "choice": choice, "time_ms": time_ms, "index": index})


def test_repeated_answer_on_a_new_connection_counts(client):
    """The first connection hangs: the server never hears the answer, nor that it is gone."""
    code = make_room(client, "Ana", "solo")
    url = f"/ws/{code}/Ana?user_id=u1&proto=4"
    with client.websocket_connect(url) as hanging:
        start(hanging)
        time.sleep(1.6)  # past the clock and the normal grace
        with client.websocket_connect(url) as new:
            assert until(new, "QUESTION")["index"] == 0
            send_answer(new, right_choice(code), 0)
            reveal = until(new, "ANSWER_REVEAL")
            assert reveal["points_gained"]["Ana"] > 500


def test_answer_gets_a_receipt_every_time_but_counts_once(client):
    code = make_room(client, "Ana")
    with client.websocket_connect(f"/ws/{code}/Ana?proto=4") as a, client.websocket_connect(f"/ws/{code}/Ben?proto=4") as b:
        until(b, "PLAYER_JOINED")
        start(a)
        choice = right_choice(code)
        send_answer(a, choice, 0)
        assert until(a, "ANSWER_RECEIVED") == {"index": 0}
        score = state.rooms[code].players["Ana"].score
        send_answer(a, choice, 0)
        assert until(a, "ANSWER_RECEIVED") == {"index": 0}
        assert state.rooms[code].players["Ana"].score == score > 0


def test_answer_for_an_earlier_question_is_ignored(client):
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana?proto=4") as a:
        start(a)
        send_answer(a, 0, 0)
        assert until(a, "QUESTION")["index"] == 1
        send_answer(a, 0, 0)
        time.sleep(0.1)
        assert state.rooms[code].answers_this_round == {}


def test_round_ends_as_soon_as_every_clock_has_run_out(client, monkeypatch):
    monkeypatch.setattr(ws, "ROUND_GRACE_SECONDS", 30)
    code = make_room(client, "Ana")
    with client.websocket_connect(f"/ws/{code}/Ana?proto=4") as a, client.websocket_connect(f"/ws/{code}/Ben?proto=4") as b:
        until(b, "PLAYER_JOINED")
        start(a)
        state.rooms[code].players["Ana"].streak = 3
        a.send_json({"action": "time_up", "index": 0})
        until(a, "ANSWER_RECEIVED")
        assert state.rooms[code].phase.value == "question", "Ben was cut off"
        send_answer(b, right_choice(code), 0)
        reveal = until(a, "ANSWER_REVEAL")
        assert "Ana" not in reveal["answers"]
        assert reveal["streaks"] == {"Ana": 0, "Ben": 1}


def test_released_apps_are_not_waited_for_longer(client):
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana?proto=3") as a:
        start(a)
        began = time.monotonic()
        until(a, "ANSWER_REVEAL")
        assert time.monotonic() - began < 2


def test_silent_new_app_does_not_hold_the_round_for_ever(client):
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana?proto=4") as a:
        start(a)
        began = time.monotonic()
        until(a, "ANSWER_REVEAL")
        assert 3 < time.monotonic() - began < 4.5
