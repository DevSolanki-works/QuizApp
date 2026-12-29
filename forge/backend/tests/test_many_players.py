"""Many players at once: shared networks, and free decks that don't repeat themselves."""

import pytest

from app.core import limiter, state
from app.core.sanitize import validate_seen
from app.services import quick_picks as qp
from tests.test_game_rooms import make_room, start, until


def play(topic, seen):
    questions = [qp.question_id(q.question) for q in qp.get_quick_pick_questions(topic, seen=seen)]
    seen += questions
    return questions


@pytest.mark.parametrize("topic", ["Cricket", "Football", "Science", "General Knowledge"])
def test_a_player_gets_no_repeats_for_five_games_whatever_others_play(topic):
    seen = []
    for _ in range(30):
        for _ in range(3):
            qp.get_quick_pick_questions(topic)  # other players
        assert not set(play(topic, seen)) & set(seen[-60:-10][-50:])


@pytest.mark.parametrize("level", ["easy", "medium", "hard"])
def test_a_level_does_not_repeat_the_last_five_games(level):
    for topic in qp.QUICK_PICK_TOPICS:
        seen = []
        for _ in range(10):
            ids = [qp.question_id(q.question) for q in qp.get_quick_pick_questions(topic, seen=seen, level=level)]
            assert not set(ids) & set(seen[-50:])
            seen += ids


def test_older_apps_get_no_repeats_from_the_last_games_either():
    qp._recent_questions.clear()
    games = [{q.question for q in qp.get_quick_pick_questions("Cricket")} for _ in range(30)]
    assert all(not game & set().union(*games[max(0, i - 5):i]) for i, game in enumerate(games))


def test_a_made_up_list_cannot_choose_the_questions():
    ids = [qp.question_id(row["question"]) for row in qp._load_bank()["Cricket"]]
    drawn = {i for _ in range(200) for i in (qp.question_id(q.question) for q in qp.get_quick_pick_questions("Cricket", seen=ids[10:]))}
    assert len(drawn) == 15


def test_odd_lists_are_ignored():
    assert validate_seen("x") == validate_seen(None) == []
    assert validate_seen(["12345678", 5, "long" * 9, None]) == ["12345678"]
    assert len(validate_seen(["12345678"] * 9999)) == 1200


def test_the_app_is_told_the_id_and_its_list_is_used(client, monkeypatch):
    from app.routers import websocket as ws
    given = []
    real = qp.get_quick_pick_questions
    monkeypatch.setattr(ws, "get_quick_pick_questions", lambda topic, seen, level: given.append(seen) or real(topic, seen=seen, level=level))
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana") as sock:
        sock.send_json({"action": "start_game", "topic": "Science", "mode": "medium", "seen": ["12345678"]})
        question = until(sock, "QUESTION")
        assert question["id"] == qp.question_id(question["text"])
        assert given == [["12345678"]]


def test_a_college_can_play_on_one_network(client):
    for i in range(40):
        room = client.post("/rooms/create", json={"host_name": f"P{i}", "play_mode": "solo"})
        assert room.status_code == 200
        with client.websocket_connect(f"/ws/{room.json()['room_code']}/P{i}") as sock:
            start(sock, "Science")


def test_a_refused_connection_says_it_is_over(client, monkeypatch):
    code = make_room(client, "Ana", "solo")
    monkeypatch.setitem(limiter.RATE_LIMITS, "ws_join", (0, 60))
    with client.websocket_connect(f"/ws/{code}/Ana") as sock:
        assert until(sock, "ERROR")["closed"] is True


def test_addresses_that_went_quiet_are_forgotten(monkeypatch):
    monkeypatch.setattr(limiter, "_PRUNE_ABOVE", 2)
    state.quiz_rate_limits.update({"room:1": [0.0], "room:2": [0.0], "room:3": []})
    assert not limiter.is_rate_limited("4", "room")
    assert list(state.quiz_rate_limits) == ["room:4"]


def test_a_duel_avoids_what_either_player_has_seen():
    ids = [qp.question_id(row["question"]) for row in qp._load_bank()["Cricket"]]
    ana, ben = ids[:30], ids[30:60]
    for _ in range(20):
        drawn = qp.get_quick_pick_questions("Cricket", 13, seen=qp.seen_by_all("Cricket", [ana, ben]))
        assert not {qp.question_id(q.question) for q in drawn} & {*ana, *ben}


def test_one_player_cannot_choose_the_questions_of_a_duel():
    ids = [qp.question_id(row["question"]) for row in qp._load_bank()["Cricket"]]
    assert len(qp.seen_by_all("Cricket", [ids[5:], []])) == len(ids) // 3
