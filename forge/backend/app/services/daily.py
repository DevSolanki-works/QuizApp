"""
The daily challenge: the same ten questions for everyone, once a day.

The questions come from the Quick Picks bank, so a day costs nothing. They and
the results are kept in Supabase (supabase/08_daily_challenge.sql), or in memory
without WALLETS_IN_DATABASE, as in tests and local runs.

A player's streak is their days in a row, counted from those results
(supabase/09_daily_streak.sql).

These functions wait on the network, so async code must call them with
asyncio.to_thread.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.core.config import settings
from app.models.quiz import Question
from app.services import profiles
from app.services.quick_picks import mixed_questions

logger = logging.getLogger(__name__)

TOPIC = "Daily Challenge"
QUESTION_COUNT = 10
COINS_PER_CORRECT = 2
STREAK_BONUSES = {3: 25, 7: 75, 30: 300}  # days in a row: coins, once per run of days
_AVOID_DAYS = 60  # matches daily_questions() in the SQL
# A new challenge starts at midnight in India, where most players are.
_INDIA = timezone(timedelta(hours=5, minutes=30))


class DailyError(RuntimeError):
    """The daily challenge could not be read or saved."""


_lock = threading.Lock()
_loaded: tuple[str, list[Question]] | None = None  # the latest day asked for

# Stand-ins for the two tables.
_local_questions: dict[str, list[dict[str, Any]]] = {}
_local_results: dict[str, dict[str, dict[str, Any]]] = {}


def _now() -> datetime:
    return datetime.now(_INDIA)


def today() -> str:
    """The current challenge's date, e.g. '2027-01-31'."""
    return _now().date().isoformat()


def _seconds_left() -> int:
    now = _now()
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((midnight - now).total_seconds())


def _rpc(function: str, **arguments: Any) -> Any:
    try:
        return profiles._db("POST", f"rpc/{function}", json=arguments)
    except (httpx.HTTPError, ValueError) as exc:
        logger.error("Daily challenge: %s failed: %s", function, type(exc).__name__)
        raise DailyError("Could not load the daily challenge. Please try again.") from exc


def questions(day: str) -> list[Question]:
    """The questions of a day, chosen the first time anyone asks for them."""
    global _loaded
    with _lock:
        if _loaded and _loaded[0] == day:
            return _loaded[1]
        if settings.WALLETS_IN_DATABASE:
            found = _rpc("daily_questions", p_day=day)
            rows, recent = found["questions"], found["recent"]
        else:
            rows, recent = _local_questions.get(day), []
        if not rows:
            try:
                chosen = [q.model_dump() for q in mixed_questions(QUESTION_COUNT, avoid=set(recent))]
            except ValueError as exc:
                logger.error("Daily challenge: %s", exc)
                raise DailyError("Could not load the daily challenge. Please try again.") from exc
            if settings.WALLETS_IN_DATABASE:
                rows = _rpc("daily_open", p_day=day, p_questions=chosen)
            else:
                rows = _local_questions[day] = chosen
        _loaded = (day, [Question(**row) for row in rows])
        return _loaded[1]


def save_result(day: str, user_id: str, score: int, correct: int) -> int | None:
    """Save a player's result. Returns their streak, or None if they already had one for that day."""
    if settings.WALLETS_IN_DATABASE:
        return _rpc("daily_save", p_day=day, p_google_id=user_id, p_score=score, p_correct=correct)
    results = _local_results.setdefault(day, {})
    if user_id in results:
        return None
    results[user_id] = {"score": score, "correct": correct}
    return _streak(day, user_id)


def _streak(day: str, user_id: str) -> int:
    """Days in a row up to `day`, or up to the day before if they haven't played `day` yet."""
    if settings.WALLETS_IN_DATABASE:
        return _rpc("daily_streak", p_day=day, p_google_id=user_id)
    played = lambda date: user_id in _local_results.get(date.isoformat(), {})
    date = datetime.fromisoformat(day).date()
    if not played(date):
        date -= timedelta(days=1)
    streak = 0
    while played(date):
        streak += 1
        date -= timedelta(days=1)
    return streak


def standing(day: str, user_id: str | None = None) -> dict[str, Any]:
    """How a day stands: players so far, the top ten, and this player's own result and streak."""
    if settings.WALLETS_IN_DATABASE:
        found = _rpc("daily_standing", p_day=day, p_google_id=user_id)
    else:
        ranked = sorted(_local_results.get(day, {}).items(), key=lambda item: -item[1]["score"])
        scores = [result["score"] for _, result in ranked]
        rows = [{"rank": scores.index(r["score"]) + 1, "name": uid, "you": uid == user_id, **r} for uid, r in ranked]
        mine = next(({k: row[k] for k in ("rank", "score", "correct")} for row in rows if row["you"]), None)
        found = {"players": len(rows), "top": rows[:10], "mine": mine}
    return {
        "day": day,
        "seconds_left": _seconds_left(),
        "coins_per_correct": COINS_PER_CORRECT,
        "streak": _streak(day, user_id) if user_id else 0,
        "streak_bonuses": [{"days": days, "coins": coins} for days, coins in STREAK_BONUSES.items()],
        **found,
    }
