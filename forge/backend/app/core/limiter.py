"""
limiter.py — Per-IP rate limiting for Forge.

SECURITY NOTE — X-Forwarded-For trust model
============================================
Cloud Run sits behind Google's load balancer, which appends the real client
IP as the LAST entry in the X-Forwarded-For chain. An attacker who sends
requests directly (e.g. via curl or a WebSocket client) can add arbitrary
IPs at the FRONT of that header, making the first entry untrustworthy.

We always extract the LAST (rightmost) XFF entry, which is the one inserted
by the infrastructure we control. This prevents rate-limit bypass via header
spoofing.

Usage in routers:
    from app.core.limiter import is_rate_limited, extract_real_ip

    ip = extract_real_ip(request)          # for HTTP endpoints
    ip = extract_real_ip_from_ws(websocket) # for WebSocket endpoints
"""

import ipaddress
import time
from fastapi import Request, WebSocket

from app.core import state


# ── Per-action limits ─────────────────────────────────────────────────────────
# Phone networks, colleges and homes put many players behind one address, so the
# limits by address only stop floods. What costs money is limited by account.
RATE_LIMITS: dict[str, tuple[int, int]] = {
    "room":     (120, 60),  # every tap on a deck opens a room
    "quiz":     (5,  60),   # AI quizzes started per minute, by account
    "ws_join":  (240, 60),  # a game is one connection, a dropped one a few more
    "friend_ask": (10, 60),  # 10 friend codes tried per minute, by account
    "feedback": (10, 86400),  # by network, because guests can send it; the app allows one a day
    "link_tap": (600, 60),  # video links opened, by everyone together
    "online":   (120, 60),  # one app asks 2-4 times a minute; many can share a network
}
_PRUNE_ABOVE = 5000  # addresses remembered before the idle ones are forgotten


def extract_real_ip(request: Request) -> str:
    """
    Extract the real client IP from an HTTP request.

    Cloud Run appends the real IP as the last entry in X-Forwarded-For.
    We trust that entry, not the (potentially spoofed) first entry.
    """
    xff = request.headers.get("X-Forwarded-For", "")
    if xff:
        # Split, strip whitespace, take the LAST entry
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            return parts[-1]

    # Fall back to direct connection IP (local dev / no proxy)
    if request.client:
        return request.client.host

    return "0.0.0.0"


def network_of(ip: str) -> str:
    """The address itself, or for IPv6 the /64 it is in: one home has billions of those."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if address.version == 4:
        return ip
    return str(ipaddress.ip_network((address, 64), strict=False))


def extract_real_ip_from_ws(websocket: WebSocket) -> str:
    """
    Extract the real client IP from a WebSocket connection.

    Same XFF trust model as HTTP — last entry wins.
    """
    xff = websocket.headers.get("X-Forwarded-For", "")
    if xff:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            return parts[-1]

    if websocket.client:
        return websocket.client.host

    return "0.0.0.0"


def is_rate_limited(
    ip: str,
    action: str = "quiz",
    limit: int | None = None,
    period: int | None = None,
) -> bool:
    """
    Check if an IP has exceeded the rate limit for an action.

    If limit/period are not supplied, the defaults from RATE_LIMITS are used.
    Returns True if the request should be blocked, False if allowed.
    """
    default_limit, default_period = RATE_LIMITS.get(action, (10, 60))
    limit  = limit  if limit  is not None else default_limit
    period = period if period is not None else default_period

    now = time.time()
    key = f"{action}:{ip}"

    if len(state.quiz_rate_limits) > _PRUNE_ABOVE:
        for other, times in list(state.quiz_rate_limits.items()):
            if not times or now - times[-1] >= RATE_LIMITS[other.partition(":")[0]][1]:
                del state.quiz_rate_limits[other]

    if key not in state.quiz_rate_limits:
        state.quiz_rate_limits[key] = []

    # Evict timestamps outside the current window
    state.quiz_rate_limits[key] = [
        ts for ts in state.quiz_rate_limits[key]
        if now - ts < period
    ]

    if len(state.quiz_rate_limits[key]) >= limit:
        return True

    state.quiz_rate_limits[key].append(now)
    return False
