"""Friends and their daily challenge results. Every call needs the player's own sign-in."""

import asyncio
from typing import Any, Callable, Optional

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.limiter import is_rate_limited
from app.services import friends
from app.services.identity import require_owner

router = APIRouter()


class PlayerRequest(BaseModel):
    user_id: str


class AskRequest(PlayerRequest):
    code: str = Field(max_length=20)


class AnswerRequest(PlayerRequest):
    id: int


async def _check(authorization: Optional[str], user_id: str) -> None:
    if not settings.FRIENDS:
        raise HTTPException(status_code=404, detail="There is no friends list.")
    await require_owner(authorization, user_id)


async def _run(action: Callable[..., dict[str, Any]], authorization: Optional[str], user_id: str, *args: Any) -> dict[str, Any]:
    await _check(authorization, user_id)
    try:
        return await asyncio.to_thread(action, user_id, *args)
    except friends.FriendsError as e:
        raise HTTPException(status_code=503, detail=str(e))


@router.post("")
async def friends_board(body: PlayerRequest, authorization: Optional[str] = Header(default=None)):
    """The player's code, friends with their results, and open requests."""
    return await _run(friends.board, authorization, body.user_id)


@router.post("/ask")
async def ask_friend(body: AskRequest, authorization: Optional[str] = Header(default=None)):
    """Ask the player with this code to be friends."""
    await _check(authorization, body.user_id)
    # By account, so that friends on one Wi-Fi don't use up each other's tries.
    if is_rate_limited(body.user_id, action="friend_ask"):
        raise HTTPException(status_code=429, detail="Too many tries. Please wait a minute.")
    return await _run(friends.ask, authorization, body.user_id, body.code)


@router.post("/accept")
async def accept_friend(body: AnswerRequest, authorization: Optional[str] = Header(default=None)):
    """Accept a request."""
    return await _run(friends.accept, authorization, body.user_id, body.id)


@router.post("/remove")
async def remove_friend(body: AnswerRequest, authorization: Optional[str] = Header(default=None)):
    """Turn down a request, take back your own, or stop being friends."""
    return await _run(friends.remove, authorization, body.user_id, body.id)


@router.post("/new-code")
async def new_friend_code(body: PlayerRequest, authorization: Optional[str] = Header(default=None)):
    """Swap the player's code for a new one."""
    return await _run(friends.new_code, authorization, body.user_id)
