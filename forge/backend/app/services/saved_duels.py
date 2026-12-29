"""
Finished duels, kept so that a player who finds nobody waiting can play against
a real player's earlier game: the same ten questions, with that player's answers
coming in when they gave them.

It always says it is an earlier game. Nothing is at stake, as in practice.

Kept in Supabase (supabase/12_saved_duels.sql), or in memory without
WALLETS_IN_DATABASE, as in tests and local runs. Only ids of the questions are
kept, so a game is dropped once its questions are gone from the bank or changed.

save() and find_rival() wait on the network, so async code must call them with
asyncio.to_thread.
"""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass
from typing import Any, Optional

import httpx

from app.core.config import settings
from app.core.sanitize import MAX_NAME_LEN, sanitize_string
from app.models.quiz import Question
from app.services import profiles
from app.services.quick_picks import questions_by_id

logger = logging.getLogger(__name__)

QUESTION_COUNT = 10
MIN_ANSWERED = 7  # with fewer, the player wasn't really there
MIN_CORRECT = 3

# One question of a game: (option chosen or None, milliseconds, points).
Answer = tuple[Optional[str], int, int]


@dataclass
class SavedRival:
    """An earlier game that someone can play against."""

    name: str
    trophies: int
    topic: str
    deck: str
    days: int  # how long ago it was played
    correct: int
    questions: list[Question]
    answers: list[Answer]


_local: list[dict[str, Any]] = []  # stand-in for the table, oldest first


def save(user_id: str, name: str, deck: str, topic: str, questions: list[str], answers: list[Answer]) -> None:
    """Keep one player's side of a finished duel. A failure is only logged."""
    correct = sum(points > 0 for _, _, points in answers)
    answered = sum(option is not None for option, _, _ in answers)
    game = {
        "deck": deck, "topic": topic, "questions": questions, "answers": [list(a) for a in answers],
        "correct": correct, "playable": answered >= MIN_ANSWERED and correct >= MIN_CORRECT,
    }
    if not settings.WALLETS_IN_DATABASE:
        _local.append({**game, "google_id": user_id, "name": name, "trophies": 0, "days": 0})
        return
    try:
        profiles._db("POST", "rpc/duel_save", json={"p_google_id": user_id, **{f"p_{k}": v for k, v in game.items()}})
    except (httpx.HTTPError, ValueError) as exc:
        logger.error("Could not save a duel: %s", type(exc).__name__)


def _candidates(user_id: str, name: str, trophies: int) -> list[dict[str, Any]]:
    if settings.WALLETS_IN_DATABASE:
        return profiles._db("POST", "rpc/duel_rivals", json={
            "p_google_id": user_id, "p_name": name, "p_trophies": trophies,
        })
    had = {g["deck"] for g in _local if g["google_id"] == user_id}
    found = [g for g in _local if g["playable"] and g["deck"] not in had and g["name"].lower() != name.lower()]
    return random.sample(found, len(found))


def find_rival(user_id: str, name: str, trophies: int) -> SavedRival | None:
    """An earlier game this player hasn't had, near them in trophies if possible."""
    if not settings.SAVED_DUELS:
        return None
    try:
        rows = _candidates(user_id, name, trophies)
    except (httpx.HTTPError, ValueError) as exc:
        logger.error("Could not look for a saved duel: %s", type(exc).__name__)
        return None
    for row in rows:
        rival_name = sanitize_string(row["name"], MAX_NAME_LEN)
        questions = questions_by_id(row["topic"], row["questions"])
        if rival_name and rival_name != name and questions and _still_right(questions, row["answers"]):
            return SavedRival(
                name=rival_name, trophies=int(row["trophies"]), topic=row["topic"], deck=row["deck"],
                days=row["days"], correct=row["correct"], questions=questions,
                answers=[tuple(a) for a in row["answers"]],
            )
    return None


def _still_right(questions: list[Question], answers: list[Any]) -> bool:
    """Whether every answer still exists and is right or wrong as it was then."""
    return len(questions) == len(answers) == QUESTION_COUNT and all(
        option is None or (option in q.options and (option == q.options[q.correct_index]) == (points > 0))
        for q, (option, _, points) in zip(questions, answers)
    )
