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
    known: list[str] = field(default_factory=list)  # what is saved, as Covered.line(): not to be written again


def normalise(text: str) -> str:
    """Reduce a topic to what matters for comparing: case, punctuation and spacing don't."""
    text = unicodedata.normalize("NFKC", text).casefold().replace("&", " and ").replace("'", "").replace("’", "")
    # Letters, marks and digits of any script. "C++" and "C#" are not "C".
    kept = "".join(c if unicodedata.category(c)[0] in "LMN" or c in "+#" else " " for c in text)
    words = kept.split()
    return " ".join([w for w in words if w not in _FILLER] or words)


def repeats_words(answer: str, question: str) -> bool:
    """Whether every word of the answer is in the question: "Which sons of Drupada fell?" "Drupada's sons"."""
    asked = {word.removesuffix("s") for word in normalise(question).split()}
    return {word.removesuffix("s") for word in normalise(answer).split()} <= asked


def topic_key(name: str, language: str) -> str:
    """The key a topic is saved under, from the name and language the AI gave it."""
    return f"{normalise(name)}|{normalise(language)}"


# Words that say nothing about which fact a question asks for.
_COMMON = set(
    "a an and are as at be been being by called can did do does famous first for from had has have he her his how "
    "in into is it its known main many much name of on or s she that the their them they this to used was were what "
    "when where which who whom whose why will with you".split()
)


class Covered:
    """
    The questions a topic already has, to recognise one that comes back in new words.

    The AI is told not to repeat them, but on a small topic it still asked the
    same famous facts again. Two questions count as the same when they share
    enough telling words: fewer when one is the other turned around, so that its
    answer is in the other's question, still fewer when they have the same answer,
    and none when that answer is more than one word. The limits were set on
    repeats from real games and on the ready-made questions. Calling two
    different questions the same costs one question; missing a repeat annoys a player.
    """

    SAME_ANSWER = 0.2
    TURNED_AROUND = 0.5  # "Which sage was a deer?" and "What was the sage Kindama disguised as?"
    OTHER_ANSWER = 0.75

    def __init__(self, topic: str, lines: list[str]) -> None:
        self._topic = self._stems(topic)
        self.lines: list[str] = []
        self._facts: list[tuple[str, str, set[str], set[str], set[str]]] = []
        for line in lines:
            question, _, answer = line.rpartition(" → ")
            self.add(question or answer, answer if question else "")

    @staticmethod
    def line(question: str, answer: str) -> str:
        return f"{question} → {answer}" if answer else question

    @staticmethod
    def _stems(text: str) -> set[str]:
        # The start of a word, so "Kaurava" and "Kauravas" are the same.
        return {word[:5] for word in normalise(text).split() if word not in _COMMON}

    def _fact(self, question: str, answer: str) -> tuple[str, str, set[str], set[str], set[str]]:
        asked, given = self._stems(question), self._stems(answer)
        return normalise(question), normalise(answer), (asked | given) - self._topic, asked, given

    def add(self, question: str, answer: str) -> None:
        self.lines.append(self.line(question, answer))
        self._facts.append(self._fact(question, answer))

    def has(self, question: str, answer: str) -> bool:
        text, result, words, asked, given = self._fact(question, answer)
        for other_text, other_result, other_words, other_asked, other_given in self._facts:
            if text == other_text:
                return True
            # The same answer counts once, as the lower limit.
            same = result == other_result
            a, b = (words - given, other_words - given) if same else (words, other_words)
            if same and len(given) > 1:
                return True  # a name or phrase, such as "Central Perk", is asked for once
            turned = (given and given <= other_asked) or (other_given and other_given <= asked)
            limit = self.SAME_ANSWER if same else self.TURNED_AROUND if turned else self.OTHER_ANSWER
            if len(a & b) >= max(2, limit * min(len(a), len(b))):
                return True
        return False

    def tells(self, sentence: str) -> bool:
        """Whether a sentence gives away a fact that was already asked for."""
        words = self._stems(sentence)
        return any(
            len(words & fact) >= max(2, len(fact) / (3 if given and given <= words else 2))
            for _, _, fact, _, given in self._facts
        )

    def names_topic(self, text: str) -> bool:
        return bool(self._topic) and self._topic <= self._stems(text)

    def mentions(self, name: str) -> int:
        """How many of the questions are about this person, place or thing."""
        name_words = self._stems(name) - self._topic
        return sum(1 for _, _, fact, _, _ in self._facts if name_words & fact)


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
