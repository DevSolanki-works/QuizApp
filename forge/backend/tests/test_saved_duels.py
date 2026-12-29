"""Duels against a real player's earlier game, for when nobody is waiting."""

import time

import pytest

from app.core import state
from app.core.config import settings
from app.routers import websocket as ws
from app.services import profiles, saved_duels
from app.services.quick_picks import get_quick_pick_questions, question_id
from tests.test_game_rooms import until


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(ws, "ANSWER_REVEAL_SECONDS", 0.02)
    monkeypatch.setattr(ws, "SAVED_ANSWER_SECONDS", 0.02)
    monkeypatch.setattr(ws, "bot_answer_delay_secs", lambda: 0.02)


def keep(user="ben-id", name="Ben", topic="Cricket", right=6, missed=(), ms=30):
    """An earlier game with the first `right` answers correct."""
    questions = get_quick_pick_questions(topic, 10)
    answers = []
    for i, q in enumerate(questions):
        if i in missed:
            answers.append((None, 0, 0))
        else:
            option = q.options[q.correct_index if i < right else (q.correct_index + 1) % 4]
            answers.append((option, ms, 150 * (2 if i >= 7 else 1) if i < right else 0))
    saved_duels.save(user, name, f"deck-{user}-{time.time()}", topic, [question_id(q.question) for q in questions], answers)
    return questions


def queue(client, user="ana-id", name="Ana"):
    return client.websocket_connect(f"/ws/duel/queue?user_id={user}&name={name}&proto=3")


def play(client, code, right, user="ana-id", name="Ana"):
    """Play a duel room to the end with the first `right` answers correct. Returns (messages, GAME_OVER)."""
    seen = []
    with client.websocket_connect(f"/ws/{code}/{name}?user_id={user}&proto=3") as sock:
        while True:
            msg = sock.receive_json()
            seen.append(msg)
            room = state.rooms[code]
            if msg["type"] == "DUEL_TOPIC_PICK":
                sock.send_json({"action": "pick_topic", "topic": room.duel_topic_options[0]})
            elif msg["type"] == "QUESTION":
                i = msg["data"]["index"]
                answer = room.questions[i].correct_index
                sock.send_json({"action": "answer", "choice": answer if i < right else (answer + 1) % 4, "time_ms": 100})
            elif msg["type"] == "GAME_OVER":
                return seen, msg["data"]


def start_saved(client, **who):
    with queue(client, **who) as sock:
        offer = until(sock, "SAVED_RIVAL")
        sock.send_json({"action": "request_saved"})
        return offer, until(sock, "MATCH_FOUND")


def test_you_play_the_same_questions_against_their_answers(client):
    questions = keep(right=6, missed=(8,))
    before = profiles.get_profile("ana-id")
    offer, match = start_saved(client)
    assert offer == {"name": "Ben", "topic": "Cricket", "correct": 6, "days": 0}
    assert (match["opponent_name"], match["saved"], match["entry_fee"]) == ("Ben", offer, 0)

    seen, over = play(client, match["room_code"], right=7)
    asked = [m["data"]["text"] for m in seen if m["type"] == "QUESTION"]
    assert asked == [q.question for q in questions]
    assert "DUEL_TOPIC_PICK" not in [m["type"] for m in seen]
    assert over["final_scores"] == {"Ana": 7 * 150, "Ben": 6 * 150}
    assert over["correct_answers"] == {"Ana": 7, "Ben": 6}
    assert (over["duel_winner"], over["is_saved_match"], over["is_bot_match"]) == ("Ana", True, True)
    after = profiles.get_profile("ana-id")
    assert (after["coins"], after["trophies"]) == (before["coins"] + 5, before["trophies"])


def test_level_scores_are_a_draw_without_sudden_death(client):
    keep(right=4)
    _, match = start_saved(client)
    seen, over = play(client, match["room_code"], right=4)
    assert over["duel_winner"] is None and over["sudden_death_count"] == 0
    assert "SUDDEN_DEATH" not in [m["type"] for m in seen]


def test_a_practice_game_becomes_a_rival_for_others_only(client):
    with client.websocket_connect("/ws/duel/queue?user_id=ana-id&name=Ana&proto=3&practice=1") as sock:
        code = until(sock, "MATCH_FOUND")["room_code"]
    play(client, code, right=5)
    for _ in range(50):
        if saved_duels._local:
            break
        time.sleep(0.02)
    assert saved_duels.find_rival("ana-id", "Ana", 0) is None
    assert saved_duels.find_rival("cat-id", "Ana", 0) is None  # two of one name can't share a room
    rival = saved_duels.find_rival("cat-id", "Cat", 0)
    assert (rival.name, rival.correct, [a[2] > 0 for a in rival.answers]) == ("Ana", 5, [True] * 5 + [False] * 5)


def test_nobody_meets_the_same_questions_twice(client):
    keep()
    _, match = start_saved(client)
    play(client, match["room_code"], right=5)
    for _ in range(50):
        if len(saved_duels._local) == 2:
            break
        time.sleep(0.02)
    assert saved_duels.find_rival("ana-id", "Ana", 0) is None
    assert saved_duels._local[0]["deck"] == saved_duels._local[1]["deck"]


def test_poor_games_and_changed_questions_are_not_offered(monkeypatch):
    keep(right=2)
    keep(missed=(0, 1, 2, 3), right=9)
    assert saved_duels.find_rival("ana-id", "Ana", 0) is None
    keep()
    assert saved_duels.find_rival("ana-id", "Ana", 0)
    saved_duels._local[-1]["questions"][3] = "gone"
    assert saved_duels.find_rival("ana-id", "Ana", 0) is None
    keep()
    saved_duels._local[-1]["answers"][0][2] = 0  # marked wrong then, right now
    assert saved_duels.find_rival("ana-id", "Ana", 0) is None
    keep()
    monkeypatch.setattr(settings, "SAVED_DUELS", False)
    assert saved_duels.find_rival("ana-id", "Ana", 0) is None


def test_no_waiting_on_a_rival_who_never_answered(client):
    keep(right=9, missed=(0,), ms=14_000)
    _, match = start_saved(client)
    started = time.time()
    play(client, match["room_code"], right=5)
    assert time.time() - started < 8  # nor 14 seconds a question once the player has answered


def test_a_real_rival_still_comes_first(client):
    keep(user="cat-id", name="Cat")
    ip = lambda n: {"X-Forwarded-For": n}
    with client.websocket_connect("/ws/duel/queue?user_id=ana-id&name=Ana", headers=ip("1.1.1.1")) as ana:
        until(ana, "SAVED_RIVAL")
        with client.websocket_connect("/ws/duel/queue?user_id=ben-id&name=Ben", headers=ip("2.2.2.2")):
            assert "is_bot" not in until(ana, "MATCH_FOUND")


def test_a_failing_database_only_means_no_offer(monkeypatch):
    def broken(*args, **kwargs):
        raise ValueError("down")

    monkeypatch.setattr(settings, "WALLETS_IN_DATABASE", True)
    monkeypatch.setattr(profiles, "_db", broken)
    assert saved_duels.find_rival("ana-id", "Ana", 0) is None
    saved_duels.save("ana-id", "Ana", "d", "Cricket", [], [])
