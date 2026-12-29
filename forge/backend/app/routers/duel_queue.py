"""
Duel matchmaking WebSocket endpoint (Sync 1v1 Duel Queue — Duel Phase 2).

Flow:
  Client connects to /ws/duel/queue?user_id=..&name=..&trophies=..
  → server tries an instant match against everyone already waiting
  → no match: player is queued, all waiters get live QUEUE_STATUS counts
  → match found: both sockets get MATCH_FOUND {room_code, opponent, h2h}
    then both clients disconnect here and join the duel room via the
    normal /ws/{room_code}/{player_name} endpoint (game loop lives there).
  Client actions: {"action": "request_bot"} → practice room vs bot,
                  {"action": "cancel"}      → leave the queue.
                  {"action": "request_saved"} → play the earlier game that
                  SAVED_RIVAL offered (see saved_duels.py).
  ?practice=1 skips the queue and goes straight to a practice room.
  POST /online tells an open app how many others are here and waiting.

The queue is per-instance, same trust model as rooms — see duels.py.
"""

import asyncio
import json
import logging
import random

from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect

from app.core.limiter import extract_real_ip, extract_real_ip_from_ws, is_rate_limited
from app.core.sanitize import sanitize_string, MAX_NAME_LEN
from app.routers.websocket import expire_if_unused
from app.services import online, saved_duels
from app.services.duels import (
    QueueEntry,
    add_to_queue,
    create_bot_duel_room,
    create_duel_room,
    create_saved_duel_room,
    duel_queue,
    find_match,
    get_h2h,
    remove_from_queue,
)
from app.services.identity import UNPROVEN_ACCOUNT_MESSAGE, socket_identity_ok
from app.services.profiles import (
    ROOM_ENTRY_FEE,
    WalletError,
    get_profile,
)

logger = logging.getLogger(__name__)
router = APIRouter()


async def _send(ws: WebSocket, msg_type: str, data: dict) -> None:
    await ws.send_text(json.dumps({"type": msg_type, "data": data}))


async def _broadcast_queue_status() -> None:
    """Tell everyone still in the queue how many others they could meet."""
    for entry in list(duel_queue.values()):
        rivals, same_network = online.rivals_waiting(entry.ip, entry.user_id)
        try:
            # "waiting" includes the player: released apps subtract them again.
            await _send(entry.websocket, "QUEUE_STATUS", {
                "waiting": rivals + 1, "same_network": same_network,
            })
        except Exception:
            remove_from_queue(entry.user_id)


async def _announce_match(a: QueueEntry, b: QueueEntry) -> bool:
    """
    Create the duel room and tell both players. Returns True on success.

    If either socket is already dead, the room is torn down and the
    surviving player is re-queued so they never get stuck in a ghost match.
    """
    from app.core import state

    room = create_duel_room(a, b)
    expire_if_unused(room.code)
    h2h = get_h2h(a.user_id, b.user_id)
    payload_for = lambda me, opp: {
        "room_code":         room.code,
        "opponent_name":     opp.name,
        "opponent_trophies": opp.trophies,
        "your_trophies":     me.trophies,
        "h2h_you":           h2h.get(me.user_id, 0),
        "h2h_them":          h2h.get(opp.user_id, 0),
        "entry_fee":         ROOM_ENTRY_FEE,
    }
    try:
        await _send(a.websocket, "MATCH_FOUND", payload_for(a, b))
        await _send(b.websocket, "MATCH_FOUND", payload_for(b, a))
    except Exception as exc:
        logger.warning("Duel match announce failed, dissolving room %s: %s", room.code, exc)
        state.rooms.pop(room.code, None)
        return False
    logger.info("Duel matched: '%s' vs '%s' → room %s", a.name, b.name, room.code)
    return True


async def _start_practice(entry: QueueEntry) -> None:
    """Open a practice room against the bot, and wait until the app moves there."""
    await _move_to_room(entry, create_bot_duel_room(entry), max(0, entry.trophies + random.randint(-20, 20)))


async def _start_saved(entry: QueueEntry) -> None:
    """The same against another player's earlier game."""
    rival = entry.saved_rival
    await _move_to_room(entry, create_saved_duel_room(entry, rival), rival.trophies, _describe(rival))


def _describe(rival: saved_duels.SavedRival) -> dict:
    return {"name": rival.name, "topic": rival.topic, "correct": rival.correct, "days": rival.days}


async def _offer_saved(entry: QueueEntry) -> None:
    """Look for an earlier game to play against, in case nobody turns up."""
    entry.saved_rival = await asyncio.to_thread(
        saved_duels.find_rival, entry.user_id, entry.name, entry.trophies
    )
    if entry.saved_rival and duel_queue.get(entry.user_id) is entry:
        try:
            await _send(entry.websocket, "SAVED_RIVAL", _describe(entry.saved_rival))
        except Exception:
            pass  # they left; the queue notices by itself


async def _move_to_room(entry: QueueEntry, room, rival_trophies: int, saved: dict | None = None) -> None:
    expire_if_unused(room.code)
    await _send(entry.websocket, "MATCH_FOUND", {
        "room_code":         room.code,
        "opponent_name":     room.duel_bot_name,
        "opponent_trophies": rival_trophies,
        "your_trophies":     entry.trophies,
        "is_bot":            True,
        "saved":             saved,
        "h2h_you":           0,
        "h2h_them":          0,
        "entry_fee":         0,
    })
    try:
        await entry.websocket.receive_text()
    except WebSocketDisconnect:
        pass


@router.post("/online")
async def still_online(request: Request, id: str = Query(min_length=8, max_length=64)) -> dict:
    """Count this app as open, and say who else is here and waiting for a duel."""
    ip = extract_real_ip(request)
    if is_rate_limited(ip, action="online"):
        raise HTTPException(status_code=429, detail="Too many requests.")
    online.seen(id)
    rivals, _ = online.rivals_waiting(ip)
    return {"online": online.others_online(id), "waiting": rivals}


@router.websocket("/ws/duel/queue")
async def duel_queue_endpoint(
    websocket: WebSocket,
    user_id: str = "",
    name: str = "",
    ticket: str | None = None,
    proto: int = 1,
    practice: bool = False,
) -> None:
    """Hold a matchmaking socket open until matched, cancelled, or disconnected."""

    await websocket.accept()

    ip = extract_real_ip_from_ws(websocket)
    if is_rate_limited(ip, action="ws_join"):
        await _send(websocket, "ERROR", {"message": "Too many players on your network. Try again in a minute."})
        await websocket.close()
        return

    clean_name = sanitize_string(name, MAX_NAME_LEN)
    if not user_id or not clean_name:
        await _send(websocket, "ERROR", {"message": "Sign in to play duels."})
        await websocket.close()
        return

    if not socket_identity_ok(user_id, ticket):
        await _send(websocket, "ERROR", {"message": UNPROVEN_ACCOUNT_MESSAGE})
        await websocket.close()
        return

    # Server-side balance check — the entry fee is charged when the duel
    # actually starts (in the room), but a player who can't afford it must
    # not be allowed to waste an opponent's time.
    try:
        profile = await asyncio.to_thread(get_profile, user_id)
    except WalletError as exc:
        await _send(websocket, "ERROR", {"message": str(exc)})
        await websocket.close()
        return
    if profile["coins"] < ROOM_ENTRY_FEE and not practice:
        await _send(websocket, "ERROR", {
            "message": f"You need {ROOM_ENTRY_FEE} coins to enter the Duel Arena.",
        })
        await websocket.close()
        return

    trophies = int(profile["trophies"])
    entry = QueueEntry(
        name=clean_name, user_id=user_id, trophies=trophies, ip=ip, websocket=websocket, proto=proto
    )
    if practice:
        await _start_practice(entry)
        return

    # ── Instant-match attempt before queueing ─────────────────────────────────
    opponent = find_match(entry)
    if opponent:
        remove_from_queue(opponent.user_id)
        if await _announce_match(entry, opponent):
            await _broadcast_queue_status()
            # Keep this socket open briefly so the client reads MATCH_FOUND,
            # then let the client close it and join the duel room.
            try:
                await websocket.receive_text()
            except WebSocketDisconnect:
                pass
            return
        # Announce failed because the opponent's socket died — fall through
        # into the queue as if they were never there.

    if not add_to_queue(entry):
        await _send(websocket, "ERROR", {"message": "You're already in the queue on another screen."})
        await websocket.close()
        return

    await _broadcast_queue_status()
    looking = asyncio.create_task(_offer_saved(entry))  # the name keeps it alive

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            action = msg.get("action") if isinstance(msg, dict) else None

            if action == "cancel":
                remove_from_queue(user_id)
                await _broadcast_queue_status()
                await _send(websocket, "QUEUE_CANCELLED", {})
                await websocket.close()
                return

            if action == "request_bot":
                remove_from_queue(user_id)
                await _broadcast_queue_status()
                await _start_practice(entry)
                return

            if action == "request_saved" and entry.saved_rival and duel_queue.get(user_id) is entry:
                remove_from_queue(user_id)
                await _broadcast_queue_status()
                await _start_saved(entry)
                return

            if action == "retry_match":
                # Client-driven periodic poll: cheap, avoids a server timer.
                opponent = find_match(entry)
                if opponent and opponent.user_id in duel_queue:
                    remove_from_queue(opponent.user_id)
                    remove_from_queue(user_id)
                    if await _announce_match(entry, opponent):
                        await _broadcast_queue_status()
                        try:
                            await websocket.receive_text()
                        except WebSocketDisconnect:
                            pass
                        return
                    add_to_queue(entry)

    except WebSocketDisconnect:
        remove_from_queue(user_id)
        await _broadcast_queue_status()
        logger.info("Duel queue: '%s' disconnected", clean_name)
