"""
Player balances: coins, trophies, tickets, power-ups and daily allowances.

In production they live in the Supabase table player_wallets, which only this
server can touch (see supabase/04_wallets.sql). The leaderboard row the apps
read is a copy that the database keeps up to date. Without
WALLETS_IN_DATABASE, as in tests and local runs, they live in a JSON file.

Every change goes through update(). These functions wait on the network, so
async code must call them with asyncio.to_thread.
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from threading import RLock
from typing import Any, Callable, TypeVar

import httpx

from app.core.config import settings
from app.models.quiz import GameMode

logger = logging.getLogger(__name__)
T = TypeVar("T")

INITIAL_TROPHIES = 50
INITIAL_COINS = 200
INITIAL_TICKETS = 3
ROOM_ENTRY_FEE = 25
# Solo, for a full game of ten right answers. Each right answer earns a tenth.
SOLO_COINS = {GameMode.EASY: 10, GameMode.MEDIUM: 15, GameMode.HARD: 20}
TUTORIAL_COINS = 20
TUTORIAL_TICKETS = 1
AD_BONUS_TTL_SECONDS = 3600

# Columns of player_wallets. Every other profile key is stored in its `data`.
_COLUMNS = (
    "coins", "trophies", "tickets_today", "ad_tickets_used_today", "last_ticket_date",
    "last_reward_date", "reward_day", "reward_cycle_completed",
)
_TIMEOUT_SECONDS = 5.0
_ATTEMPTS = 5


class WalletError(RuntimeError):
    """A balance could not be read or saved."""


class NotEnoughCoins(ValueError):
    """The player can't afford this."""


def _new_profile(user_id: str) -> dict[str, Any]:
    return {
        "id": user_id,
        "coins": float(INITIAL_COINS),
        "trophies": INITIAL_TROPHIES,
        "tickets_today": INITIAL_TICKETS,
    }


# ── File store (tests and local runs) ─────────────────────────────────────────

_file_lock = RLock()


def _load_file() -> dict[str, dict[str, Any]]:
    path = settings.PROFILE_STORE_PATH
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as fh:
        try:
            data = json.load(fh)
        except json.JSONDecodeError:
            return {}
    return data if isinstance(data, dict) else {}


def _save_file(store: dict[str, dict[str, Any]]) -> None:
    path = settings.PROFILE_STORE_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(store, fh, indent=2, sort_keys=True)
    os.replace(tmp_path, path)


# ── Database store ────────────────────────────────────────────────────────────

_http = httpx.Client(timeout=_TIMEOUT_SECONDS)


def _db(method: str, path: str, **kwargs: Any) -> Any:
    """Call the Supabase REST API with the server's secret key."""
    key = settings.SUPABASE_SECRET_KEY
    response = _http.request(
        method,
        f"{settings.SUPABASE_URL}/rest/v1/{path}",
        headers={"apikey": key, "Authorization": f"Bearer {key}", "Prefer": "return=representation"},
        **kwargs,
    )
    response.raise_for_status()
    return response.json() if response.content else None


def _open_row(user_id: str) -> dict[str, Any] | None:
    """The player's wallet row, or None if they have never signed in."""
    rows = _db("POST", "rpc/wallet_open", json={"p_google_id": user_id})
    return rows[0] if rows else None


def _row_to_profile(row: dict[str, Any]) -> dict[str, Any]:
    return {**row["data"], "id": row["google_id"], **{c: row[c] for c in _COLUMNS}, "coins": float(row["coins"])}


def _retry_pause(attempt: int) -> None:
    time.sleep(0.1 * 2 ** attempt)


def _update_row(user_id: str, change: Callable[[dict[str, Any]], T]) -> T:
    """Apply `change` to a wallet exactly once, whatever else is writing it.

    The save only goes through if the row is still the version that was read.
    `last_op` tells a save that timed out but did land from one that didn't.
    """
    op = uuid.uuid4().hex
    result: Any = None
    for attempt in range(_ATTEMPTS):
        try:
            row = _open_row(user_id)
            if row is None:
                raise WalletError("No saved balance for this account. Please sign in again.")
            if row["last_op"] == op:
                return result
            profile = _row_to_profile(row)
            result = change(profile)
            saved = _db(
                "PATCH",
                "player_wallets",
                params={"google_id": f"eq.{user_id}", "version": f"eq.{row['version']}"},
                json={
                    **{c: profile[c] for c in _COLUMNS},
                    "data": {k: v for k, v in profile.items() if k not in _COLUMNS and k != "id"},
                    "version": row["version"] + 1,
                    "last_op": op,
                    "updated_at": "now",
                },
            )
            if saved:
                return result
        except httpx.HTTPError as exc:
            logger.warning("Balance save attempt %d failed: %s", attempt + 1, type(exc).__name__)
        _retry_pause(attempt)
    raise WalletError("Could not reach your saved balance. Please try again.")


# ── Public API ────────────────────────────────────────────────────────────────

def get_profile(user_id: str) -> dict[str, Any]:
    """Read a player's balances. Someone unknown reads as a new player."""

    if not settings.WALLETS_IN_DATABASE:
        with _file_lock:
            return _load_file().get(user_id) or _new_profile(user_id)
    for attempt in range(2):
        try:
            row = _open_row(user_id)
            return _row_to_profile(row) if row else _new_profile(user_id)
        except httpx.HTTPError as exc:
            logger.warning("Balance read failed: %s", type(exc).__name__)
            _retry_pause(attempt)
    raise WalletError("Could not reach your saved balance. Please try again.")


def update(user_id: str, change: Callable[[dict[str, Any]], T]) -> T:
    """Change a player's balances and return what `change` returns.

    `change` edits the profile it is given. It may run again if someone else
    saved first, so it must not have other side effects. If it raises, nothing
    is saved.
    """

    if settings.WALLETS_IN_DATABASE:
        return _update_row(user_id, change)
    with _file_lock:
        store = _load_file()
        profile = store.get(user_id) or _new_profile(user_id)
        result = change(profile)
        store[user_id] = profile
        _save_file(store)
        return result


def delete_profile(user_id: str) -> None:
    """Permanently remove a player's balances and leaderboard row."""

    if settings.WALLETS_IN_DATABASE:
        try:
            _db("POST", "rpc/wallet_delete", json={"p_google_id": user_id})
        except httpx.HTTPError as exc:
            raise WalletError("Could not delete the saved balance.") from exc
        return
    with _file_lock:
        store = _load_file()
        store.pop(user_id, None)
        _save_file(store)


def can_afford_entry(user_id: str) -> bool:
    """Return whether a player has enough coins for a room entry fee."""

    return float(get_profile(user_id)["coins"]) >= ROOM_ENTRY_FEE


def spend_coins(profile: dict[str, Any], amount: float, message: str = "Not enough coins.") -> None:
    """Take coins from a profile inside update(), or raise NotEnoughCoins."""

    if float(profile["coins"]) < amount:
        raise NotEnoughCoins(message)
    profile["coins"] = float(profile["coins"]) - amount


def charge_entry_fee(user_id: str) -> None:
    """Take one room entry fee, or raise NotEnoughCoins."""

    update(user_id, lambda profile: spend_coins(profile, ROOM_ENTRY_FEE))


def apply_delta(
    user_id: str, coins_delta: float = 0, trophies_delta: int = 0, ad_bonus: float = 0
) -> dict[str, Any]:
    """Pay out a game or a refund. Neither balance can drop below zero.

    `ad_bonus` is the extra the player may collect once, by watching an ad on
    the results screen; see claim_ad_bonus().
    """

    def change(profile: dict[str, Any]) -> dict[str, Any]:
        trophies_before = int(profile["trophies"])
        profile["coins"] = max(0.0, float(profile["coins"]) + coins_delta)
        profile["trophies"] = max(0, trophies_before + trophies_delta)
        if ad_bonus > 0:
            profile["ad_bonus"] = {"coins": ad_bonus, "expires": time.time() + AD_BONUS_TTL_SECONDS}
        return {**profile, "trophies_delta": profile["trophies"] - trophies_before}

    return update(user_id, change)


def claim_ad_bonus(user_id: str, coins: float) -> dict[str, Any]:
    """Pay the ad bonus the player's last game left them, at most once.

    `coins` is what the app asks for; it can lower the payout, never raise it.
    """

    def change(profile: dict[str, Any]) -> dict[str, Any]:
        bonus = profile.pop("ad_bonus", None)
        if not bonus or bonus["expires"] < time.time() or not coins > 0:
            raise ValueError("There is no bonus to collect.")
        profile["coins"] = float(profile["coins"]) + min(coins, bonus["coins"])
        return dict(profile)

    return update(user_id, change)


def claim_tutorial_reward(user_id: str) -> dict[str, Any]:
    """Pay the tutorial reward, once per account."""

    def change(profile: dict[str, Any]) -> dict[str, Any]:
        already = bool(profile.get("tutorial_reward_claimed"))
        if not already:
            profile["tutorial_reward_claimed"] = True
            profile["coins"] = float(profile["coins"]) + TUTORIAL_COINS
            profile["tickets_today"] = int(profile["tickets_today"]) + TUTORIAL_TICKETS
        return {"ok": not already, "already_claimed": already,
                "coins": profile["coins"], "trophies": profile["trophies"]}

    return update(user_id, change)


def solo_rewards(correct_answers: int, mode: GameMode) -> tuple[float, int]:
    """Solo Mode rewards: coins for each right answer, more for harder questions.

    Solo grants coins only. Trophies are a competitive rank earned/lost
    exclusively through Duel Mode matchmaking, so the trophy delta here is
    always zero (decided July 2026).
    """

    return float(correct_answers * SOLO_COINS[mode] // 10), 0  # whole coins only
