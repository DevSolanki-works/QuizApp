"""Question sourcing, the backup model, and reporting a wrong question."""

import asyncio
import json

import httpx
import pytest

from app.routers import websocket as ws
from app.services import ai, quick_picks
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


def quiz(count=12):
    return json.dumps([
        {"fact": "f", "question": f"Q{i}?", "answer": f"right{i}", "wrong": ["x", "y", "z"]}
        for i in range(count)
    ])


@pytest.fixture
def gemini(monkeypatch):
    """Fake Gemini: replies[model] is a reply, an exception or a delay in seconds."""
    asked, replies = [], {}

    async def ask(_client, model, *_args, **_kwargs):
        asked.append(model)
        reply = replies[model]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, (int, float)):
            await asyncio.sleep(reply)
        return reply, {}

    monkeypatch.setattr(ai, "ask_gemini", ask)
    monkeypatch.setattr(ai, "ATTEMPT_TIMEOUTS", (0.05, 0.05))
    monkeypatch.setattr(ai.settings, "GEMINI_API_KEY", "test")
    monkeypatch.setattr(ai.settings, "GEMINI_MODEL", "main")
    monkeypatch.setattr(ai.settings, "GEMINI_BACKUP_MODEL", "backup")
    return asked, replies


def test_a_good_reply_never_asks_the_backup(gemini):
    asked, replies = gemini
    replies["main"] = quiz()
    qs = asyncio.run(ai.generate_questions("Anything"))
    assert asked == ["main"] and len(qs) == 10
    assert all(q.options[q.correct_index].startswith("right") and q.source == "main" for q in qs)


@pytest.mark.parametrize("failure", [
    RuntimeError("HTTP 404: model retired"), httpx.ConnectError("down"), 5, quiz()[:200], quiz(9), "{}",
], ids=["retired", "network", "slow", "cut off", "too few", "wrong shape"])
def test_backup_model_takes_over(gemini, failure):
    asked, replies = gemini
    replies.update(main=failure, backup=quiz())
    qs = asyncio.run(ai.generate_questions("Anything"))
    assert asked == ["main", "backup"]
    assert len(qs) == 10 and qs[0].source == "backup"


def test_both_models_failing_is_an_error(gemini):
    _, replies = gemini
    replies.update(main=RuntimeError("no"), backup=RuntimeError("no"))
    with pytest.raises(RuntimeError):
        asyncio.run(ai.generate_questions("Anything"))


def test_both_attempts_fit_in_the_start_timeout():
    assert sum(ai.ATTEMPT_TIMEOUTS) < ws.GENERATION_TIMEOUT_SECONDS


def test_unusable_questions_are_skipped():
    items = json.loads(quiz(10)) + [
        "text", {"question": "Q?", "answer": "a", "wrong": ["b", "c"]},
        {"question": "Q?", "answer": "a", "wrong": ["A", "b", "c"]},
        {"question": "Q?", "answer": "All of the above", "wrong": ["a", "b", "c"]},
    ]
    assert len(ai.parse_quiz(json.dumps(items[::-1]))) == 10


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
