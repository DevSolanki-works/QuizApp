"""
Friends, and how they do against each other on the daily challenge.

A player shares a private code (or a link with it), the other player asks with
it, and the first one accepts. There is no search and no list of suggestions,
because Forge has teenagers: only someone who was given a code can ask. See
supabase/10_friends.sql, which holds the rules.

These functions wait on the network, so async code must call them with
asyncio.to_thread.
"""

from __future__ import annotations

import logging
import secrets
from typing import Any

import httpx

from app.services import daily, profiles

logger = logging.getLogger(__name__)

CODE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # nothing that looks alike, such as O and 0
CODE_LENGTH = 8


class FriendsError(RuntimeError):
    """The friends list could not be read or saved."""


def _rpc(function: str, **arguments: Any) -> Any:
    try:
        return profiles._db("POST", f"rpc/{function}", json=arguments)
    except (httpx.HTTPError, ValueError) as exc:
        logger.error("Friends: %s failed: %s", function, type(exc).__name__)
        raise FriendsError("Could not load your friends. Please try again.") from exc


def _code(user_id: str, replace: bool = False) -> str:
    for _ in range(3):
        new = "".join(secrets.choice(CODE_LETTERS) for _ in range(CODE_LENGTH))
        code = _rpc("friend_code", p_google_id=user_id, p_new=new, p_replace=replace)
        if code:
            return code
    raise FriendsError("Could not make your friend code. Please try again.")


def board(user_id: str) -> dict[str, Any]:
    """The player's code, their friends with today's and this week's results, and open requests."""
    found = _rpc("friends_board", p_google_id=user_id, p_day=daily.today())
    return {"code": _code(user_id), "seconds_left": daily.seconds_left(), **found}


def ask(user_id: str, code: str) -> dict[str, Any]:
    """Ask the player with this code to be friends. `result` says what came of it."""
    result = _rpc("friend_ask", p_google_id=user_id, p_code=code.replace(" ", "").upper())
    return {"result": result, **board(user_id)}


def accept(user_id: str, request_id: int) -> dict[str, Any]:
    _rpc("friend_accept", p_google_id=user_id, p_id=request_id)
    return board(user_id)


def remove(user_id: str, request_id: int) -> dict[str, Any]:
    """Turn down a request, take back your own, or stop being friends."""
    _rpc("friend_remove", p_google_id=user_id, p_id=request_id)
    return board(user_id)


def new_code(user_id: str) -> dict[str, Any]:
    """Swap the player's code, so that the old one stops working. Friends stay."""
    _code(user_id, replace=True)
    return board(user_id)
