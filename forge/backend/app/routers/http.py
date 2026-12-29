"""Thin REST endpoints for Forge room setup and health checks."""

import asyncio
import logging
import random
import string

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Header
from pydantic import BaseModel
from typing import Any, Callable, Literal, Optional, TypeVar

from app.core import state
from app.core.config import settings
from app.core.limiter import is_rate_limited, extract_real_ip
from app.core.sanitize import MAX_NAME_LEN, sanitize_string
from app.models.quiz import DEFAULT_PLAY_MODE, GameStatus, PlayMode, Room
from app.routers.websocket import expire_if_unused
from app.services import daily, lucky_draw, powerups, profiles, tickets
from app.services.identity import create_play_ticket, delete_sign_in, require_owner
from app.services.push import delete_token

logger = logging.getLogger(__name__)
router = APIRouter()
T = TypeVar("T")


# ── Request / response models ─────────────────────────────────────────────────

class CreateRoomRequest(BaseModel):
    host_name: str = "Host"
    play_mode: PlayMode = DEFAULT_PLAY_MODE
    user_id: str | None = None
    daily: bool = False  # today's challenge; always solo


class CreateRoomResponse(BaseModel):
    room_code: str
    host_name: str
    ws_url: str
    play_mode: PlayMode


class RewardRequest(BaseModel):
    user_id: str
    coins_delta: float = 20


class SyncRequest(BaseModel):
    user_id: str
    coins: float
    trophies: int


class BuyTicketsRequest(BaseModel):
    user_id: str
    num_tickets: int


class TicketUserRequest(BaseModel):
    user_id: str


class DailyRewardTicketRequest(BaseModel):
    user_id: str
    day: int


class SyncTicketsRequest(BaseModel):
    user_id: str
    tickets_today: int
    ad_tickets_used_today: int = 0
    last_ticket_date: str = ""

class DeleteAccountRequest(BaseModel):
    user_id: str


class LuckySpinRequest(BaseModel):
    user_id: str
    is_respin: bool = False


class BuyPowerupRequest(BaseModel):
    user_id: str
    powerup_id: str

# ── Helpers ───────────────────────────────────────────────────────────────────

async def _wallet(action: Callable[..., T], *args: Any) -> T:
    """Run a balance operation off the event loop, as an HTTP result or error."""
    try:
        return await asyncio.to_thread(action, *args)
    except ValueError as e:  # the player can't do this right now
        raise HTTPException(status_code=400, detail=str(e))
    except profiles.WalletError as e:
        raise HTTPException(status_code=503, detail=str(e))


def _generate_room_code() -> str:
    """Generate a unique four-character alphanumeric room code."""
    while True:
        code = "".join(random.choices(string.ascii_uppercase + string.digits, k=4))
        if code not in state.rooms:
            return code


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("/health")
async def health_check():
    """Return a lightweight health response used for startup warming."""
    return {
        "status": "ok",
        "active_rooms": len(state.rooms),
    }


@router.post("/rooms/create", response_model=CreateRoomResponse)
async def create_room(body: CreateRoomRequest, request: Request):
    """Create a waiting solo or classic room in process memory."""
    ip = extract_real_ip(request)

    if is_rate_limited(ip, action="room"):
        logger.warning("Rate limit hit for IP %s (create_room)", ip)
        raise HTTPException(
            status_code=429,
            detail="Too many rooms created. Please wait a minute before starting another!",
        )

    if body.daily and not settings.DAILY_CHALLENGE:
        raise HTTPException(status_code=404, detail="There is no daily challenge.")
    play_mode = PlayMode.SOLO if body.daily else body.play_mode

    # Cleaned exactly like the name in the room URL, so the host's connection
    # is recognised as the host.
    host_name = sanitize_string(body.host_name, MAX_NAME_LEN) or "Host"
    code = _generate_room_code()
    room = Room(
        code=code,
        host=host_name,
        status=GameStatus.WAITING,
        play_mode=play_mode,
        daily=body.daily,
    )
    state.rooms[code] = room
    expire_if_unused(code)

    return CreateRoomResponse(
        room_code=code,
        host_name=host_name,
        ws_url=f"/ws/{code}/{host_name}",
        play_mode=play_mode,
    )


@router.get("/rooms/{code}")
async def get_room(code: str):
    """Return public room metadata for validation and debugging."""
    room = state.rooms.get(code.upper())
    if not room:
        raise HTTPException(status_code=404, detail="Room not found")

    return {
        "code":             room.code,
        "host":             room.host,
        "status":           room.status,
        "play_mode":        room.play_mode,
        "phase":            room.phase,
        "players":          list(room.players.keys()),
        "connected":        [p.name for p in room.players.values() if p.websocket is not None],
        "locked":           room.locked,
        "teams":            dict(room.teams),
        "team_names":       dict(room.team_names),
        "team_topics":      dict(room.team_topics),
        "current_question": room.current_q_index,
    }


async def _daily(action: Callable[..., T], user_id: str | None, *args: str) -> T:
    """Run a daily challenge function for today, off the event loop."""
    if not settings.DAILY_CHALLENGE:
        raise HTTPException(status_code=404, detail="There is no daily challenge.")
    try:
        return await asyncio.to_thread(action, daily.today(), user_id, *args)
    except daily.DailyError as e:
        raise HTTPException(status_code=503, detail=str(e))


@router.get("/daily")
async def daily_challenge(background: BackgroundTasks, user_id: str | None = None):
    """Today's challenge: how long it lasts, who is leading, and this player's result."""
    background.add_task(daily.clear_ended_streaks)
    return await _daily(daily.standing, user_id)


@router.get("/daily/ranks")
async def daily_ranks(by: Literal["today", "week", "streak"], user_id: str | None = None):
    """The best players on the daily challenge, and this player's own place."""
    return await _daily(daily.ranks, user_id, by)


@router.post("/daily/rescue-streak")
async def rescue_daily_streak(
    body: TicketUserRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Give back a streak lost by missing yesterday, after a rewarded ad. Returns today's challenge."""
    await require_owner(authorization, body.user_id)
    if not await _daily(daily.rescue_streak, body.user_id):
        raise HTTPException(status_code=409, detail="There is no streak to get back.")
    return await _daily(daily.standing, body.user_id)


@router.get("/tickets/{user_id}")
async def get_tickets(user_id: str):
    """Return the user's current generation ticket state."""
    return await _wallet(tickets.get_tickets, user_id)


@router.post("/tickets/buy")
async def buy_tickets(
    body: BuyTicketsRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Buy generation tickets with coins after verifying account ownership."""
    await require_owner(authorization, body.user_id)
    return await _wallet(tickets.buy_tickets_with_coins, body.user_id, body.num_tickets)



@router.post("/tickets/bonus-generation-grant")
async def grant_bonus_generation_endpoint(
    body: TicketUserRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Grant one bonus free generation from the Custom Topic Rewarded Interstitial."""
    await require_owner(authorization, body.user_id)
    return await _wallet(tickets.grant_bonus_generation, body.user_id)



@router.post("/tickets/ad-grant")
async def grant_ticket_for_ad(
    body: TicketUserRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Grant one generation ticket after a rewarded ad completes."""
    await require_owner(authorization, body.user_id)
    result = await _wallet(tickets.grant_ad_ticket, body.user_id)
    if not result["ok"]:
        raise HTTPException(status_code=400, detail="Daily ad ticket cap reached.")
    return result



@router.post("/tickets/daily-reward-grant")
async def grant_daily_reward_tickets_endpoint(
    body: DailyRewardTicketRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Grant the ticket part of a claimed daily reward after ownership check."""
    await require_owner(authorization, body.user_id)
    return await _wallet(tickets.daily_reward_tickets, body.user_id)



@router.post("/play-ticket")
async def play_ticket(
    body: TicketUserRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Issue the signed proof of account the app sends when opening a game socket."""
    await require_owner(authorization, body.user_id)
    return create_play_ticket(body.user_id)


@router.post("/lucky-draw/state")
async def lucky_draw_state(
    body: TicketUserRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Return today's spin availability + wheel layout."""
    await require_owner(authorization, body.user_id)
    return await _wallet(lucky_draw.get_state, body.user_id)



@router.post("/lucky-draw/spin")
async def lucky_draw_spin(
    body: LuckySpinRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Roll the daily lucky draw server-side and apply the prize."""
    await require_owner(authorization, body.user_id)
    return await _wallet(lucky_draw.spin, body.user_id, body.is_respin)



@router.post("/powerups/state")
async def powerups_state(
    body: TicketUserRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Return the power-up catalog plus this user's owned counts."""
    await require_owner(authorization, body.user_id)
    return await _wallet(powerups.get_state, body.user_id)



@router.post("/powerups/buy")
async def powerups_buy(
    body: BuyPowerupRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Buy one power-up with coins (server-authoritative balance check)."""
    await require_owner(authorization, body.user_id)
    return await _wallet(powerups.buy, body.user_id, body.powerup_id)



@router.post("/tickets/sync")
async def sync_tickets_endpoint(
    body: SyncTicketsRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Return the real ticket counters.

    Apps up to Android 1.6.9 and iOS 1.1.3 send their own numbers here. They
    are ignored: the server's balance is the real one.
    """
    await require_owner(authorization, body.user_id)
    return await _wallet(tickets.get_tickets, body.user_id)



@router.post("/tutorial/claim-reward")
async def tutorial_claim_reward(
    body: DeleteAccountRequest,  # reuses the simple {user_id} shape
    authorization: Optional[str] = Header(default=None),
):
    """
    One-time tutorial completion reward, gated server-side per account
    (not per-device) so uninstall/reinstall cannot be used to farm this
    repeatedly with the same Google account.
    """
    await require_owner(authorization, body.user_id)
    return await _wallet(profiles.claim_tutorial_reward, body.user_id)



@router.post("/economy/reward")
async def ad_coin_reward(
    body: RewardRequest,
    authorization: Optional[str] = Header(default=None),
):
    """
    Pay the coins a player earns by watching an ad on the results screen.

    The game just played decides how much there is to collect, and it can be
    collected once. coins_delta can't raise it.
    """
    await require_owner(authorization, body.user_id)
    profile = await _wallet(profiles.claim_ad_bonus, body.user_id, body.coins_delta)
    return {"coins": profile["coins"], "trophies": profile["trophies"]}



@router.post("/economy/sync")
async def sync_profile_endpoint(
    body: SyncRequest,
    authorization: Optional[str] = Header(default=None),
):
    """
    Return the real balance.

    Apps up to Android 1.6.9 and iOS 1.1.3 send their own numbers here. They
    are ignored: the server's balance is the real one.
    """
    await require_owner(authorization, body.user_id)
    profile = await _wallet(profiles.get_profile, body.user_id)
    return {"coins": profile["coins"], "trophies": profile["trophies"]}

@router.post("/account/delete")
async def delete_account(
    body: DeleteAccountRequest,
    authorization: Optional[str] = Header(default=None),
):
    """
    Permanently delete a player's notification token, balances, leaderboard
    row and sign-in record, after checking that the caller owns the account.

    The sign-in record goes last: until then the player can simply try again.
    """
    await require_owner(authorization, body.user_id)
    await delete_token(body.user_id)
    await _wallet(profiles.delete_profile, body.user_id)
    await delete_sign_in(authorization, body.user_id)
    return {"deleted": True}
