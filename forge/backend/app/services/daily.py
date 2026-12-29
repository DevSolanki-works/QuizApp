"""
The daily challenge: the same ten questions for everyone, once a day.

The questions come from the Quick Picks bank, so a day costs nothing. They and
the results are kept in Supabase (supabase/08_daily_challenge.sql), or in memory
without WALLETS_IN_DATABASE, as in tests and local runs.

A player's streak is their days in a row, counted from those results
(supabase/09_daily_streak.sql). Whoever missed one day can get theirs back the
day after, before playing, by watching an ad.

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

_streaks_cleared_on = ""  # the last day clear_ended_streaks() ran

# Stand-ins for the tables.
_local_questions: dict[str, list[dict[str, Any]]] = {}
_local_results: dict[str, dict[str, dict[str, Any]]] = {}
_local_rescues: set[tuple[str, str]] = set()  # (day, player)


def _now() -> datetime:
    return datetime.now(_INDIA)


def today() -> str:
    """The current challenge's date, e.g. '2027-01-31'."""
    return _now().date().isoformat()


def seconds_left() -> int:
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
    kept = lambda date: _played(date, user_id) or (date, user_id) in _local_rescues
    if not kept(day):
        day = _before(day)
    streak = 0
    while kept(day):
        streak += _played(day, user_id)
        day = _before(day)
    return streak


def _played(day: str, user_id: str) -> bool:
    return user_id in _local_results.get(day, {})


def _before(day: str, days: int = 1) -> str:
    return (datetime.fromisoformat(day).date() - timedelta(days=days)).isoformat()


def _lost_streak(day: str, user_id: str) -> int:
    """The streak a player can still get back on `day`: they missed only the day before. Otherwise 0."""
    if settings.WALLETS_IN_DATABASE:
        return _rpc("daily_lost_streak", p_day=day, p_google_id=user_id)
    missed, last = _before(day), _before(day, 2)
    if (_played(day, user_id) or _played(missed, user_id) or (missed, user_id) in _local_rescues
            or not _played(last, user_id)):
        return 0
    return _streak(last, user_id)


def rescue_streak(day: str, user_id: str) -> bool:
    """Get back the streak a player lost the day before. False if there is none."""
    if settings.WALLETS_IN_DATABASE:
        return _rpc("daily_rescue", p_day=day, p_google_id=user_id)
    if not _lost_streak(day, user_id):
        return False
    _local_rescues.add((_before(day), user_id))
    return True


def clear_ended_streaks() -> None:
    """
    Once a day, set the ended streaks of the older kind to 0. App versions up to
    1.8.0 (iPhone 1.1.5) show those in Ranks, and only correct their own player's.
    """
    global _streaks_cleared_on
    if not settings.WALLETS_IN_DATABASE or _streaks_cleared_on == today():
        return
    _streaks_cleared_on = today()
    try:
        logger.info("Cleared %s ended streaks", _rpc("clear_ended_streaks"))
    except DailyError:
        _streaks_cleared_on = ""  # already logged; the next visitor tries again


def ranks(day: str, user_id: str | None, by: str) -> dict[str, Any]:
    """The best 50 by "today" or "week" (score) or "streak" (days in a row), and this player's own place."""
    if not settings.WALLETS_IN_DATABASE:
        return {"top": [], "mine": None}
    return _rpc("daily_ranks", p_day=day, p_by=by, p_google_id=user_id)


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
    streak = _streak(day, user_id) if user_id else 0
    return {
        "day": day,
        "seconds_left": seconds_left(),
        "coins_per_correct": COINS_PER_CORRECT,
        "streak": streak,
        "lost_streak": _lost_streak(day, user_id) if user_id and not streak else 0,
        "streak_bonuses": [{"days": days, "coins": coins} for days, coins in STREAK_BONUSES.items()],
        **found,
    }
