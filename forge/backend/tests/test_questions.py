"""Question sourcing, writing with AI, and reporting a wrong question."""

import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx
import pytest

from app.core import state
from app.core.sanitize import validate_topic
from app.routers import websocket as ws
from app.services import ai, quick_picks, tickets
from tests.test_game_rooms import answer, make_room, start, until


def test_general_knowledge_is_served_from_the_bank():
    qs = quick_picks.get_quick_pick_questions("General Knowledge")
    assert len({q.question for q in qs}) == 10


def test_bank_answers_are_spread_over_all_four_positions():
    bank = {row["question"]: row for rows in quick_picks._load_bank().values() for row in rows}
    seen = [0, 0, 0, 0]
    for _ in range(60):
        for q in quick_picks.get_quick_pick_questions("Biology"):
            row = bank[q.question]
            assert q.options[q.correct_index] == row["options"][row["correct_index"]]
            seen[q.correct_index] += 1
    assert min(seen) > 90  # 150 each on average; the first position used to get about 50


def quiz(first=0, count=12):
    return "".join(
        json.dumps({"fact": "f", "question": f"Q{i}?", "answer": f"right{i}", "wrong": ["x", "y", "z"]}) + "\n"
        for i in range(first, first + count)
    )


class FakeStream:
    """A streamed reply: text parts, exceptions to raise and seconds to wait."""

    def __init__(self, parts, stop_reason):
        self.parts, self.stop_reason = parts, stop_reason

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    @property
    async def text_stream(self):
        for part in self.parts:
            if isinstance(part, Exception):
                raise part
            if isinstance(part, (int, float)):
                await asyncio.sleep(part)
            else:
                yield part

    async def get_final_message(self):
        return SimpleNamespace(stop_reason=self.stop_reason)


async def no_source(topic, covered, titles):
    return ""


@pytest.fixture
def claude(monkeypatch):
    """Fake Claude. Returns the requests made and the replies to give, in order."""
    requests, replies = [], []

    class Client:
        def __init__(self, **_):
            self.messages = self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def create(self, **request):
            raise anthropic.AnthropicError("no list of pages")

        def stream(self, **request):
            requests.append(request["messages"][0]["content"])
            reply = replies.pop(0)
            parts, stop_reason = reply if isinstance(reply, tuple) else (reply, "end_turn")
            return FakeStream(parts, stop_reason)

    monkeypatch.setattr(anthropic, "AsyncAnthropic", Client)
    monkeypatch.setattr(ai, "FIRST_QUESTION_SECONDS", 0.05)
    monkeypatch.setattr(ai, "NEXT_QUESTION_SECONDS", 0.05)
    monkeypatch.setattr(ai.sources, "find", no_source)
    monkeypatch.setattr(ai.settings, "ANTHROPIC_API_KEY", "test")
    monkeypatch.setattr(ai.settings, "ANTHROPIC_MODEL", "haiku")
    return requests, replies


def write(topic="Anything"):
    async def collect():
        return [q async for q in ai.write_questions(topic) if not isinstance(q, ai.TopicName)]

    return asyncio.run(collect())


def test_a_good_reply_is_not_paid_for_twice(claude):
    requests, replies = claude
    text = quiz()
    replies.append([text[i:i + 7] for i in range(0, len(text), 7)])  # lines arrive in pieces
    qs = write()
    assert requests == ["TOPIC: Anything\nDIFFICULTY: medium"]
    assert [q.options[q.correct_index] for q in qs] == [f"right{i}" for i in range(10)]
    assert all(q.source == "haiku" and q.level == "medium" for q in qs)


@pytest.mark.parametrize("topic", quick_picks.QUICK_PICK_TOPICS)
@pytest.mark.parametrize("level", ["easy", "medium", "hard"])
def test_a_free_deck_asks_only_questions_of_the_chosen_level(topic, level):
    qs = quick_picks.get_quick_pick_questions(topic, level=level)
    assert len({q.question for q in qs}) == 10 and {q.level for q in qs} == {level}
    if topic != "General Knowledge":  # it mixes the others
        rows = [row for row in quick_picks._load_bank()[topic] if row["level"] == level]
        assert len(rows) >= 36  # fewer would soon repeat


@pytest.mark.parametrize("mode", ["easy", "medium", "hard"])
def test_every_question_gets_30_seconds_and_the_chosen_level(client, mode):
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana") as sock:
        sock.send_json({"action": "start_game", "topic": "Movies", "mode": mode})
        assert until(sock, "GAME_STARTING")["time_limit_ms"] == 30_000
        assert until(sock, "QUESTION")["time_limit_ms"] == 30_000
        assert {q.level for q in state.rooms[code].questions} == {mode}


@pytest.mark.parametrize("ending", [
    [RuntimeError("connection lost")], [5], [quiz(3, 1)[:30]], [quiz(0, 3)],
], ids=["dropped", "stalled", "cut off", "repeats itself"])
def test_a_second_request_asks_only_for_what_is_missing(claude, ending):
    requests, replies = claude
    replies.extend([[quiz(0, 3), *ending], [quiz(1)]])
    qs = write()
    assert len({q.question for q in qs}) == 10
    assert len(requests) == 2 and "Q0? → right0\nQ1? → right1\nQ2? → right2" in requests[1]


def test_failing_every_time_is_an_error(claude):
    requests, replies = claude
    replies.extend([[RuntimeError("no")]] * ai.ATTEMPTS)
    with pytest.raises(RuntimeError):
        write()
    assert len(requests) == ai.ATTEMPTS


@pytest.mark.parametrize("reply", [['{"unsuitable": true}'], ([], "refusal")], ids=["declined", "blocked"])
def test_an_unsuitable_topic_is_not_tried_again(claude, reply):
    requests, replies = claude
    replies.append(reply)
    with pytest.raises(ai.UnsuitableTopic):
        write()
    assert len(requests) == 1


def test_unusable_lines_are_skipped(claude):
    _, replies = claude
    bad = [
        "```json", "[", "text", "{broken", '{"question": 5, "answer": "a", "wrong": 1}',
        '{"question": "Q?", "answer": "a", "wrong": ["b", "c"]}',
        '{"question": "Q?", "answer": "a", "wrong": ["A", "b", "c"]}',
        '{"question": "Which clan is Sasuke Uchiha from?", "answer": "The Uchiha", "wrong": ["b", "c", "d"]}',
        '{"question": "Which sons of Drupada fell?", "answer": "Drupada\'s sons", "wrong": ["b", "c", "d"]}',
        '{"question": "Q?", "answer": "All of the above", "wrong": ["a", "b", "c"]}',
    ]
    replies.append(["\n".join(bad) + "\n" + quiz(0, 10).replace("}\n", "},\n") + "]\n```"])
    assert len(write()) == 10


def custom_game(sock, topic="Volcanoes"):
    sock.send_json({"action": "start_game", "topic": topic, "mode": "medium"})


def play(sock):
    """Answer every question and return their texts and the final result."""
    texts = []
    while True:
        msg = sock.receive_json()
        assert msg["type"] != "ERROR", msg
        if msg["type"] == "QUESTION":
            texts.append(msg["data"]["text"])
            answer(sock)
        elif msg["type"] == "GAME_OVER":
            return texts, msg["data"]


def test_the_game_starts_while_later_questions_are_still_being_written(client, claude, monkeypatch):
    _, replies = claude
    monkeypatch.setattr(ai, "NEXT_QUESTION_SECONDS", 5)
    # The second question comes later than the first round takes to play.
    replies.append([quiz(0, 1), 1, quiz(1, 11)])
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=u1") as sock:
        started = time.monotonic()
        custom_game(sock)
        assert until(sock, "GAME_STARTING")["total_questions"] == 10
        assert until(sock, "QUESTION")["text"] == "Q0?"
        assert time.monotonic() - started < 0.8
        answer(sock)
        texts, result = play(sock)
    assert texts == [f"Q{i}?" for i in range(1, 10)]
    assert result["total_questions"] == 10
    assert tickets.get_tickets("u1")["free_generations_used_today"] == 1


def test_a_quiz_that_breaks_off_is_finished_from_the_bank_and_refunded(client, claude):
    _, replies = claude
    replies.extend([[quiz(0, 2), RuntimeError("no")], [5], [5]])
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=u1") as sock:
        custom_game(sock)
        texts, result = play(sock)
    assert texts[:2] == ["Q0?", "Q1?"] and len(set(texts)) == 10
    assert result["total_questions"] == 10
    assert tickets.get_tickets("u1")["free_generations_used_today"] == 0


@pytest.mark.parametrize("topic, reply, message", [
    ("Volcanoes", ['{"unsuitable": true}'], "another one"),
    ("hentai quiz", None, "another one"),
    ("Volcanoes", [RuntimeError("down")], "Try again"),
], ids=["AI declines", "blocked word", "AI down"])
def test_a_quiz_that_cannot_start_leaves_players_in_the_lobby_for_free(client, claude, topic, reply, message):
    requests, replies = claude
    if reply:
        replies.extend([reply] * ai.ATTEMPTS)
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=u1") as sock:
        custom_game(sock, topic)
        while (msg := sock.receive_json())["type"] != "ERROR":
            assert msg["type"] not in ("GAME_STARTING", "QUESTION")
        assert message in msg["data"]["message"]
        assert bool(requests) == bool(reply)
        start(sock)  # and the next game works
    assert tickets.get_tickets("u1")["free_generations_used_today"] == 0


def test_a_slow_start_shows_the_loading_screen(client, claude, monkeypatch):
    _, replies = claude
    monkeypatch.setattr(ai, "FIRST_QUESTION_SECONDS", 5)
    monkeypatch.setattr(ws, "LOADING_SCREEN_AFTER_SECONDS", 0.05)
    replies.append([0.5, quiz()])
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=u1") as sock:
        custom_game(sock)
        started = time.monotonic()
        until(sock, "GAME_STARTING")
        assert time.monotonic() - started < 0.4
        until(sock, "QUESTION")


@pytest.mark.parametrize("topic", ["Suicide Squad", "World War 2", "Essex", "Breaking Bad", "Moby-Dick", "Drugs in sport"])
def test_ordinary_topics_are_not_blocked(topic):
    assert validate_topic(topic) == (topic, None)


@pytest.mark.parametrize("topic", ["Porn stars", "how to make a pipe bomb", "NSFW anime"])
def test_adult_and_harmful_topics_are_blocked(topic):
    assert validate_topic(topic)[1]


def test_player_can_report_a_question_once_its_answer_is_shown(client, monkeypatch):
    saved = []

    async def save(question, topic, chosen):
        saved.append((question, topic, chosen))

    monkeypatch.setattr(ws, "save_report", save)
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana") as sock:
        text = start(sock)["text"]
        for index in (0, 5, -1, True, "0", None):  # nothing is revealed yet
            sock.send_json({"action": "report_question", "index": index})
        answer(sock, 2)
        until(sock, "ANSWER_REVEAL")
        assert saved == []
        for _ in range(2):  # tapping twice counts once
            sock.send_json({"action": "report_question", "index": 0})
            assert until(sock, "QUESTION_REPORTED") == {"index": 0, "saved": True}
    [(question, topic, chosen)] = saved
    assert (question.question, topic, chosen, question.source) == (text, "Science", 2, "bank")


def test_a_report_that_was_not_saved_says_so_and_can_be_retried(client, monkeypatch):
    results = [httpx.ConnectError("down"), None]

    async def save(*_):
        if error := results.pop(0):
            raise error

    monkeypatch.setattr(ws, "save_report", save)
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana") as sock:
        start(sock)
        answer(sock)
        until(sock, "ANSWER_REVEAL")
        for expected in (False, True):
            sock.send_json({"action": "report_question", "index": 0})
            assert until(sock, "QUESTION_REPORTED")["saved"] is expected


def test_the_server_starts_without_loading_the_ai_library():
    code = "import main, sys; sys.exit('anthropic' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parents[1]).returncode == 0
