"""
The question bank: AI-written questions saved in Supabase and reused.

Playing a topic adds to its bank, so the AI is paid only for a new topic or for
players who have used up the saved questions. The choosing happens in the
database (supabase/07_question_bank.sql); this module calls it.

The bank is a bonus: every failure here is logged and the AI writes the quiz.
"""

from __future__ import annotations

import logging
import unicodedata
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import settings
from app.models.quiz import Question

logger = logging.getLogger(__name__)

DRAW_TIMEOUT_SECONDS = 2.0  # players are waiting
SAVE_TIMEOUT_SECONDS = 10.0
# "IPL quiz" is the same topic as "IPL".
_FILLER = {"quiz", "quizzes", "trivia", "questions"}


@dataclass
class Draw:
    """What the bank had for one game."""

    topic: str | None = None  # None: nobody has typed this wording before
    questions: list[Question] = field(default_factory=list)
    known: list[str] = field(default_factory=list)  # saved questions the AI should not write again


def normalise(text: str) -> str:
    """Reduce a topic to what matters for comparing: case, punctuation and spacing don't."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("&", " and ").replace("'", "").replace("’", "")
    # Letters, marks and digits of any script. "C++" and "C#" are not "C".
    kept = "".join(c if unicodedata.category(c)[0] in "LMN" or c in "+#" else " " for c in text)
    words = kept.split()
    return " ".join([w for w in words if w not in _FILLER] or words)


def topic_key(name: str, language: str) -> str:
    """The key a topic is saved under, from the name and language the AI gave it."""
    return f"{normalise(name)}|{normalise(language)}"


def _wording(topic: str) -> str:
    # A topic of only symbols or emoji has nothing left to compare.
    return normalise(topic) or topic


async def _call(function: str, timeout: float, **arguments: Any) -> Any:
    key = settings.SUPABASE_SECRET_KEY
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(
            f"{settings.SUPABASE_URL}/rest/v1/rpc/{function}",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            json=arguments,
        )
        response.raise_for_status()
        return response.json() if response.content else None


async def draw(wording: str, players: list[str], count: int, level: str, topic: str | None = None) -> Draw:
    """
    Take up to `count` saved questions of this difficulty that none of these players has had.

    `topic` is the key the AI gave an unknown wording. Empty when the bank is
    off or can't be reached.
    """
    if not settings.QUESTION_BANK:
        return Draw()
    try:
        found = await _call(
            "bank_draw", DRAW_TIMEOUT_SECONDS,
            p_wording=_wording(wording), p_players=players, p_count=count, p_topic=topic,
            p_level=level,
        )
        return Draw(found["topic"], [Question(**q) for q in found["questions"]], found["known"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        logger.error("Could not read the question bank for '%s': %s: %s", wording, type(e).__name__, e)
        return Draw()


async def save(wording: str, topic: str, questions: list[Question], players: list[str]) -> None:
    """Add new questions to a topic, and link the wording to it."""
    if not settings.QUESTION_BANK:
        return
    try:
        await _call(
            "bank_save", SAVE_TIMEOUT_SECONDS,
            p_wording=_wording(wording), p_topic=topic, p_players=players,
            p_questions=[q.model_dump() for q in questions],
        )
    except httpx.HTTPError as e:
        logger.error("Could not save questions on '%s': %s: %s", wording, type(e).__name__, e)
