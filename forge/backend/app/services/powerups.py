"""
Power-Ups for Forge — coin-purchased, inventory-held, used mid-game.

DESIGN (July 2026):
  Power-ups are a pure COIN SINK — the first recurring one in the economy
  (coins previously only left via room entry fees). Players buy them in the
  Shop, hold them as an inventory dict in their saved profile (see
  profiles.py), and spend them in-game via the room WebSocket's
  "use_powerup" action.

MODE RULES (enforced in websocket.py, catalogued here):
  - Solo / Classic / Team: FIFTY_FIFTY, TIME_FREEZE, DOUBLE_POINTS.
    Each type usable at most once per question per player.
  - Duel: all four types incl. the duel-exclusive TIME_STEAL, but a player
    may use at most TWO power-ups per match and never the same type twice —
    keeps duels primarily a skill contest, not a wallet contest.

The server is authoritative for every effect: 50/50 reveals wrong indices
only server-side, DOUBLE_POINTS doubles at scoring time, TIME_FREEZE
extends the server round timeout, TIME_STEAL is broadcast server-side.
"""

from __future__ import annotations

from typing import Any

from app.services import profiles

# id → catalog entry. `duel_only` types never appear in other modes;
# `modes` lists where the power-up may be used.
# Repriced July 2026 — original prices (25-40) sat ABOVE the generation
# ticket's 25-coin anchor despite power-ups being single-round, consumable
# effects with no lasting value outside Duel. New prices rank below the
# ticket, scaled by real impact: Time Freeze (lowest impact) cheapest,
# Time Steal (Duel-only, directly swings a 50-coin pot) highest. Still
# costs a full Solo win to afford one — not so cheap it invites spamming,
# but no longer priced as if a single question-effect outranks an entire
# custom AI quiz.
POWERUP_CATALOG: dict[str, dict[str, Any]] = {
    "fifty_fifty": {
        "name": "50/50",
        "icon": "➗",
        "price": 15,
        "desc": "Removes two wrong answers on the current question.",
        "modes": ["solo", "classic", "team", "duel"],
    },
    "time_freeze": {
        "name": "Time Freeze",
        "icon": "❄️",
        "price": 10,
        "desc": "Adds 5 bonus seconds to your clock on the current question.",
        "modes": ["solo", "classic", "team", "duel"],
    },
    "double_points": {
        "name": "Double Points",
        "icon": "✨",
        "price": 15,
        "desc": "Your next correct answer scores 2x points.",
        "modes": ["solo", "classic", "team", "duel"],
    },
    "time_steal": {
        "name": "Time Steal",
        "icon": "⏳",
        "price": 20,
        "desc": "Steals 5 seconds from your opponent's clock. Duels only!",
        "modes": ["duel"],
    },
}

# Duel fairness caps (see module docstring).
DUEL_MAX_POWERUPS_PER_MATCH = 2
FREEZE_BONUS_SECONDS = 5
STEAL_SECONDS = 5


class PowerupError(ValueError):
    """Raised when a purchase or consumption cannot be performed."""


def _counts(profile: dict[str, Any]) -> dict[str, int]:
    """How many of each power-up a player owns."""
    owned = profile.get("powerups") or {}
    return {pid: int(owned.get(pid, 0)) for pid in POWERUP_CATALOG}


def catalog_payload() -> list[dict[str, Any]]:
    """Catalog in a stable, client-renderable shape."""
    return [{"id": pid, **entry} for pid, entry in POWERUP_CATALOG.items()]


def get_state(user_id: str) -> dict[str, Any]:
    """Return the catalog plus this user's owned counts."""
    return {"catalog": catalog_payload(), "inventory": _counts(profiles.get_profile(user_id))}


def buy(user_id: str, powerup_id: str) -> dict[str, Any]:
    """Buy one power-up with coins. Raises ValueError if that isn't possible."""
    entry = POWERUP_CATALOG.get(powerup_id)
    if not entry:
        raise PowerupError("Unknown power-up.")

    def change(profile: dict[str, Any]) -> dict[str, Any]:
        profiles.spend_coins(
            profile, entry["price"], f"Not enough coins — {entry['name']} costs {entry['price']} 🪙."
        )
        counts = _counts(profile)
        counts[powerup_id] += 1
        profile["powerups"] = counts
        return {"coins": profile["coins"], "inventory": counts}

    return profiles.update(user_id, change)


def consume(user_id: str, powerup_id: str) -> bool:
    """Spend one owned power-up. Returns False if the player has none."""
    if powerup_id not in POWERUP_CATALOG:
        return False

    def change(profile: dict[str, Any]) -> None:
        counts = _counts(profile)
        if counts[powerup_id] < 1:
            raise PowerupError("None left.")
        counts[powerup_id] -= 1
        profile["powerups"] = counts

    try:
        profiles.update(user_id, change)
    except PowerupError:
        return False
    return True


def give_back(user_id: str, powerup_id: str) -> None:
    """Return a power-up that was spent but never took effect."""

    def change(profile: dict[str, Any]) -> None:
        counts = _counts(profile)
        counts[powerup_id] += 1
        profile["powerups"] = counts

    profiles.update(user_id, change)


def allowed_in_mode(powerup_id: str, play_mode: str) -> bool:
    """True if this power-up may be used in the given play mode."""
    entry = POWERUP_CATALOG.get(powerup_id)
    return bool(entry and play_mode in entry["modes"])
