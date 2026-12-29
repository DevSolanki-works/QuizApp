"""Saving AI-written questions and reusing them, with a stand-in for the database.

The database's own rules are tested in supabase/tests/after_07.sql, and both
together in test_wallet_database.py.
"""

import asyncio
import json

import httpx
import pytest

from app.core.config import settings
from app.models.quiz import Question
from app.services import ai, bank, tickets
from tests.test_game_rooms import make_room, until
from tests.test_questions import claude, custom_game, play, quiz  # noqa: F401 (claude is a fixture)

NAME = json.dumps({"topic": "Indian Premier League", "language": "English"}) + "\n"
KEY = "indian premier league|english"


def saved_questions(count):
    return [Question(question=f"Saved {i}?", options=list("abcd"), correct_index=1, source="haiku") for i in range(count)]


@pytest.fixture
def stock(monkeypatch):
    """Fake bank: `stock.wordings` and `stock.fresh` are what it holds, `stock.saved` what it was given."""

    class Stock:
        wordings: dict = {}
        fresh: list = []
        saved: list = []
        draws: list = []

    stock = Stock()
    stock.wordings, stock.fresh, stock.saved, stock.draws = {}, [], [], []

    async def draw(wording, players, count, level, topic=None):
        stock.draws.append((wording, players, count, level, topic))
        topic = topic or stock.wordings.get(wording)
        if not topic:
            return bank.Draw()
        taken, stock.fresh = stock.fresh[:count], stock.fresh[count:]
        return bank.Draw(topic, taken, ["Known?"])

    async def save(wording, topic, questions, players):
        stock.saved.append((wording, topic, [q.question for q in questions], players))

    monkeypatch.setattr(bank, "draw", draw)
    monkeypatch.setattr(bank, "save", save)
    return stock


def run_quiz(topic="IPL"):
    async def go():
        live = ai.LiveQuiz(topic, ["u1"])
        await live.wait_for(ai.QUIZ_SIZE)
        await live._task
        return live

    return asyncio.run(go())


def test_a_known_topic_needs_no_ai(claude, stock):
    requests, _ = claude
    stock.wordings, stock.fresh = {"IPL": KEY}, saved_questions(12)
    live = run_quiz()
    assert len(live.questions) == 10 and requests == [] and stock.saved == []


def test_a_new_topic_is_written_and_saved_under_its_name(claude, stock):
    _, replies = claude
    replies.append([NAME + quiz()])
    live = run_quiz()
    assert [q.question for q in live.questions] == [f"Q{i}?" for i in range(10)]
    assert stock.saved == [("IPL", KEY, [f"Q{i}?" for i in range(10)], ["u1"])]


def test_only_the_missing_questions_are_written(claude, stock):
    requests, replies = claude
    stock.wordings, stock.fresh = {"IPL": KEY}, saved_questions(6)
    replies.append([NAME + quiz()])
    live = run_quiz()
    assert len({q.question for q in live.questions}) == 10
    assert "Known?" in requests[0]
    assert stock.saved[0][2] == ["Q0?", "Q1?", "Q2?", "Q3?"]
    assert len(stock.draws) == 1  # the name line changes nothing for a known wording


def test_a_new_wording_of_a_saved_topic_stops_the_ai(claude, stock):
    requests, replies = claude
    stock.fresh = saved_questions(10)
    replies.append([NAME, RuntimeError("nothing after the name should be read")])
    live = run_quiz("ipl cricket league")
    assert all(q.question.startswith("Saved") for q in live.questions)
    assert len(requests) == 1 and stock.draws[1] == ("ipl cricket league", ["u1"], 10, "medium", KEY)


def test_a_question_the_bank_just_supplied_is_not_asked_twice(claude, stock):
    _, replies = claude
    stock.fresh = [Question(question="q0?", options=list("abcd"), correct_index=0, source="haiku")]
    replies.append([NAME + quiz()])
    live = run_quiz()
    assert len({q.question.casefold() for q in live.questions}) == 10


def test_a_quiz_that_breaks_off_saves_what_was_written(claude, stock):
    _, replies = claude
    replies.extend([[NAME + quiz(0, 2), RuntimeError("no")], [5], [5]])
    live = run_quiz()
    assert live.topped_up and len(live.questions) == 10
    assert stock.saved[0][2] == ["Q0?", "Q1?"]


def test_an_unnamed_or_declined_topic_is_not_saved(claude, stock):
    _, replies = claude
    replies.append([quiz()])
    assert len(run_quiz().questions) == 10
    replies.append(['{"unsuitable": true}'])
    with pytest.raises(ai.UnsuitableTopic):
        run_quiz()
    assert stock.saved == []


def test_a_game_from_the_bank_plays_like_any_other_and_uses_the_free_play(client, claude, stock):
    stock.wordings, stock.fresh = {"Volcanoes": KEY}, saved_questions(10)
    code = make_room(client, "Ana", "solo")
    with client.websocket_connect(f"/ws/{code}/Ana?user_id=u1") as sock:
        custom_game(sock)
        assert until(sock, "GAME_STARTING")["total_questions"] == 10
        texts, result = play(sock)
    assert len(set(texts)) == 10 and result["total_questions"] == 10
    assert stock.draws[0][1] == ["u1"]
    assert tickets.get_tickets("u1")["free_generations_used_today"] == 1


@pytest.mark.parametrize("reply", [httpx.Response(500), httpx.Response(200, json={"odd": 1}), httpx.ConnectTimeout("slow")])
def test_a_broken_bank_never_stops_a_game(claude, monkeypatch, reply):
    _, replies = claude

    class Client:
        def __init__(self, **_): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *_): return False

        async def post(self, url, **_):
            if isinstance(reply, Exception):
                raise reply
            reply.request = httpx.Request("POST", url)
            return reply

    monkeypatch.setattr(settings, "QUESTION_BANK", True)
    monkeypatch.setattr(bank.httpx, "AsyncClient", Client)
    replies.append([NAME + quiz()])
    assert len(run_quiz().questions) == 10


@pytest.mark.parametrize("a, b", [
    ("IPL", "  ipl quiz! "), ("Tom & Jerry", "tom and jerry"), ("Schindler's List", "schindlers list"), ("Spider-Man", "spider man"),
])
def test_wordings_that_mean_the_same(a, b):
    assert bank.normalise(a) == bank.normalise(b)


@pytest.mark.parametrize("a, b", [("C", "C++"), ("C", "C#"), ("IPL", "IPL 2016"), ("किला", "कला"), ("Quiz", "")])
def test_wordings_that_do_not(a, b):
    assert bank.normalise(a) != bank.normalise(b)
