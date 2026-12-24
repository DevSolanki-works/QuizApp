"""
Generation ticket balances for Forge custom quiz creation.

REDESIGNED (July 2026): Tickets are now a pure, persistent balance —
architecturally identical to coins. They never reset on a calendar basis.
The daily-limited allowance (2 free custom-topic generations/day) is a
completely separate counter, checked only at the moment a custom-topic
game is started (see use_generation()). This intentionally isolates the
one piece of genuinely date-sensitive logic in the whole ticket system
into a single function, rather than smearing "is this a new day?" checks
across every ticket-touching function like the old design did.

The `tickets_today` field name is kept as-is (rather than renamed to
`tickets`) purely to avoid an extra Supabase column-rename migration —
despite the name, it is now a persistent balance with no reset semantics,
exactly like `coins`.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from app.services import profiles

DAILY_FREE_GENERATIONS = 2
DAILY_AD_TICKET_CAP = 5
DAILY_BONUS_GENERATION_CAP = 5
COINS_PER_TICKET = 25
DAILY_REWARD_TICKETS = {
    1: 1,
    2: 1,
    3: 1,
    4: 1,
    5: 2,
    6: 3,
    7: 5,
}


class TicketError(ValueError):
    """Raised when a ticket or free-generation operation cannot be completed."""


def _today() -> str:
    """Return today's UTC-local ISO date string for daily-reset checks."""

    return date.today().isoformat()


def _roll_over_day(profile: dict[str, Any]) -> dict[str, Any]:
    """Fill in missing counters and reset the daily ones. Never touches the balance."""

    today = _today()
    profile.setdefault("tickets_today", 0)
    if profile.get("last_ticket_date") != today:
        profile["ad_tickets_used_today"] = 0
        profile["last_ticket_date"] = today
    if profile.get("last_free_generation_date") != today:
        profile["free_generations_used_today"] = 0
        profile["bonus_generations_today"] = 0
        profile["last_free_generation_date"] = today
    return profile


def _ticket_state(profile: dict[str, Any]) -> dict[str, Any]:
    """Return the public ticket + free-generation payload for API consumers."""

    return {
        "user_id": profile["id"],
        "tickets_today": int(profile["tickets_today"]),  # persistent balance despite the name
        "ad_tickets_used_today": int(profile["ad_tickets_used_today"]),
        "last_ticket_date": str(profile["last_ticket_date"]),
        "free_generations_used_today": int(profile["free_generations_used_today"]),
        "daily_free_generations": DAILY_FREE_GENERATIONS,
        "daily_ad_cap": DAILY_AD_TICKET_CAP,
        "coins_per_ticket": COINS_PER_TICKET,
    }


def get_tickets(user_id: str) -> dict[str, Any]:
    """Return current ticket + free-generation state."""

    return _ticket_state(_roll_over_day(profiles.get_profile(user_id)))


def use_generation(user_id: str) -> dict[str, Any]:
    """
    Consume one custom-topic generation for a game start.

    Prefers the free daily allowance (DAILY_FREE_GENERATIONS/day); falls
    back to spending one ticket from the balance if the free allowance is
    exhausted. Raises TicketError if neither is available.

    Returns the resulting state plus a "source" key: "free" or "ticket",
    so the caller can refund the correct thing if generation later fails.
    """

    def change(profile: dict[str, Any]) -> dict[str, Any]:
        _roll_over_day(profile)
        if profile["free_generations_used_today"] < DAILY_FREE_GENERATIONS:
            profile["free_generations_used_today"] += 1
            source = "free"
        elif profile["tickets_today"] > 0:
            profile["tickets_today"] -= 1
            source = "ticket"
        else:
            raise TicketError("Out of free generations and tickets today.")
        return {"source": source, **_ticket_state(profile)}

    return profiles.update(user_id, change)


def grant_bonus_generation(user_id: str) -> dict[str, Any]:
    """
    Grant one extra free generation for today, after a rewarded ad. It can push
    free_generations_used_today negative, which means "more than usual today".
    """

    def change(profile: dict[str, Any]) -> dict[str, Any]:
        _roll_over_day(profile)
        if profile.get("bonus_generations_today", 0) >= DAILY_BONUS_GENERATION_CAP:
            raise TicketError("Daily bonus limit reached.")
        profile["bonus_generations_today"] = profile.get("bonus_generations_today", 0) + 1
        profile["free_generations_used_today"] -= 1
        return _ticket_state(profile)

    return profiles.update(user_id, change)


def refund_generation(user_id: str, source: str) -> dict[str, Any]:
    """Undo use_generation() after a failed quiz generation. `source` is
    the value returned by use_generation() — "free" or "ticket"."""

    def change(profile: dict[str, Any]) -> dict[str, Any]:
        _roll_over_day(profile)
        if source == "free":
            profile["free_generations_used_today"] -= 1
        else:
            profile["tickets_today"] += 1
        return _ticket_state(profile)

    return profiles.update(user_id, change)


def grant_ad_ticket(user_id: str) -> dict[str, Any]:
    """Grant one rewarded-ad ticket into the balance, enforcing the daily ad cap."""

    def change(profile: dict[str, Any]) -> dict[str, Any]:
        _roll_over_day(profile)
        ok = profile["ad_tickets_used_today"] < DAILY_AD_TICKET_CAP
        if ok:
            profile["tickets_today"] += 1
            profile["ad_tickets_used_today"] += 1
        return {"ok": ok, **_ticket_state(profile)}

    return profiles.update(user_id, change)


def buy_tickets_with_coins(user_id: str, num_tickets: int) -> dict[str, Any]:
    """Buy tickets into the balance for coins, with no daily purchase cap."""

    if num_tickets <= 0:
        raise TicketError("num_tickets must be greater than zero.")
    cost = COINS_PER_TICKET * int(num_tickets)

    def change(profile: dict[str, Any]) -> dict[str, Any]:
        _roll_over_day(profile)
        profiles.spend_coins(profile, cost, "Insufficient coins.")
        profile["tickets_today"] += int(num_tickets)
        return {**_ticket_state(profile), "coins": profile["coins"], "cost": cost}

    return profiles.update(user_id, change)


def daily_reward_tickets(user_id: str) -> dict[str, Any]:
    """Report the tickets that came with today's daily reward.

    The database pays coins and tickets together when the app claims the reward
    (claim_daily_reward in supabase/04_wallets.sql). Apps then ask for the
    tickets here, so this only tells them what they already got.
    """

    profile = _roll_over_day(profiles.get_profile(user_id))
    # The claim is dated by the player's own calendar, up to a day off from ours.
    claimed = str(profile.get("last_reward_date", "")) >= (date.today() - timedelta(days=1)).isoformat()
    granted = DAILY_REWARD_TICKETS.get(int(profile.get("reward_day", 0)), 0) if claimed else 0
    return {"ok": claimed, "granted": granted, **_ticket_state(profile)}
