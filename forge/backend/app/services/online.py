"""
Who has the app open right now, so nobody waits for a duel in an empty app.

Each open app sends a random ID, made at launch, every ONLINE_PING_SECONDS.
Nothing about the player is kept with it, and it is forgotten a minute after
the app closes. Kept in memory like rooms, because there is one server.
"""

import time

from app.core import state
from app.services.duels import ALLOW_SAME_IP, duel_queue

FRESH_SECONDS = 70    # the app asks every 30s, so one lost request doesn't matter
MAX_TRACKED   = 5000  # more than this is somebody making up IDs

# First app version (?proto=) that sends its ID. Older ones only count while in a game.
ONLINE_PROTO = 3

_last_seen: dict[str, float] = {}


def seen(app_id: str) -> None:
    """Note that this app is open, and forget the ones that have gone."""
    now = time.time()
    for other, at in list(_last_seen.items()):
        if now - at > FRESH_SECONDS:
            del _last_seen[other]
    if app_id in _last_seen or len(_last_seen) < MAX_TRACKED:
        _last_seen[app_id] = now


def others_online(app_id: str = "") -> int:
    """How many people besides this one have the app open."""
    now = time.time()
    count = sum(1 for other, at in _last_seen.items() if other != app_id and now - at <= FRESH_SECONDS)
    count += sum(
        1 for room in state.rooms.values() for p in room.players.values()
        if p.websocket is not None and p.proto < ONLINE_PROTO
    )
    return count + sum(1 for entry in duel_queue.values() if entry.proto < ONLINE_PROTO)


def rivals_waiting(ip: str, user_id: str = "") -> tuple[int, int]:
    """Players waiting for a duel: (could be matched with this one, on the same network).

    Two players on one network are never matched (see find_match), so counting
    them as rivals would promise a duel that can't happen.
    """
    others = [e for e in duel_queue.values() if e.user_id != user_id]
    blocked = 0 if ALLOW_SAME_IP else sum(1 for e in others if e.ip == ip)
    return len(others) - blocked, blocked
