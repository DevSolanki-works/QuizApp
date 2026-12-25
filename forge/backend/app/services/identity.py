"""Work out which player account a request or game socket really belongs to.

The account ID used everywhere (leaderboard.google_id, profiles, rooms) is the
Google `sub`, or "apple:<sub>" for Apple sign-ins.

That ID must NOT be read from the token's `user_metadata`: any signed-in user
can rewrite their own user_metadata (supabase.auth.updateUser), so it can be
set to somebody else's ID. The provider identities that Supabase Auth recorded
at sign-in can't be edited by the user, so those are what we trust.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from typing import Optional

import httpx
import jwt as pyjwt
from fastapi import HTTPException
from jwt import PyJWKClient

from app.core.config import settings

logger = logging.getLogger(__name__)

IDENTITY_CACHE_SECONDS = 60 * 60
IDENTITY_CACHE_MAX = 5000
IDENTITY_TIMEOUT_SECONDS = 5.0
PLAY_TICKET_SECONDS = 60 * 60
_PLAY_TICKET_AUDIENCE = "forge-play"
UNPROVEN_ACCOUNT_MESSAGE = "Please update Forge, or sign in again, to play with your account."

_jwks_client: PyJWKClient | None = None
# { Supabase user UUID: (fetched_at, account IDs) }
_identity_cache: dict[str, tuple[float, frozenset[str]]] = {}


def _get_jwks_client() -> PyJWKClient:
    """Lazily fetch + cache Supabase's public signing-key set."""
    global _jwks_client
    if _jwks_client is None:
        _jwks_client = PyJWKClient(f"{settings.SUPABASE_URL}/auth/v1/.well-known/jwks.json")
    return _jwks_client


def _verified_supabase_user(token: str) -> str:
    """Check the token's signature and expiry, and return the Supabase user UUID."""
    try:
        # Supabase signs with a rotating ES256 key, not the legacy HS256 secret.
        key = _get_jwks_client().get_signing_key_from_jwt(token)
        payload = pyjwt.decode(token, key.key, algorithms=["ES256"], audience="authenticated")
    except pyjwt.PyJWKClientConnectionError as exc:
        logger.error("Could not load Supabase signing keys: %s", exc)
        raise HTTPException(status_code=503, detail="Could not check your sign-in. Please try again.")
    except pyjwt.PyJWTError as exc:
        logger.warning("Rejected Supabase token: %s", exc)
        raise HTTPException(status_code=401, detail="Invalid or expired authentication token.")
    if not payload.get("sub"):
        raise HTTPException(status_code=401, detail="Token missing account identity.")
    return payload["sub"]


def _fetch_account_ids(token: str) -> frozenset[str]:
    """Ask Supabase Auth which Google/Apple identities this user signed in with."""
    try:
        response = httpx.get(
            f"{settings.SUPABASE_URL}/auth/v1/user",
            headers={"apikey": settings.SUPABASE_ANON_KEY, "Authorization": f"Bearer {token}"},
            timeout=IDENTITY_TIMEOUT_SECONDS,
        )
        if response.status_code in (401, 403):
            raise HTTPException(status_code=401, detail="Invalid or expired authentication token.")
        response.raise_for_status()
        identities = response.json().get("identities") or []
    except (httpx.HTTPError, ValueError) as exc:
        logger.error("Identity lookup failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not check your sign-in. Please try again.")

    ids = set()
    for identity in identities:
        provider_id = identity.get("id")  # the provider's own user ID, despite the name
        if not provider_id:
            continue
        if identity.get("provider") == "google":
            ids.add(str(provider_id))
        elif identity.get("provider") == "apple":
            ids.add(f"apple:{provider_id}")
    return frozenset(ids)


def _owns_account(token: str, user_id: str) -> bool:
    supabase_uid = _verified_supabase_user(token)
    cached = _identity_cache.get(supabase_uid)
    if cached and time.time() - cached[0] < IDENTITY_CACHE_SECONDS and user_id in cached[1]:
        return True
    # Also looked up again on a mismatch, in case they just linked a second provider.
    ids = _fetch_account_ids(token)
    if len(_identity_cache) >= IDENTITY_CACHE_MAX:
        _identity_cache.clear()
    _identity_cache[supabase_uid] = (time.time(), ids)
    return user_id in ids


async def require_owner(authorization: Optional[str], user_id: str) -> None:
    """Raise 401/403 unless the Bearer token belongs to the account `user_id`."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme != "Bearer" or not token:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if not await asyncio.to_thread(_owns_account, token, user_id):
        raise HTTPException(
            status_code=403,
            detail="Token does not match the requested user account.",
        )



def _delete_sign_in(token: str, user_id: str) -> None:
    supabase_uid = _verified_supabase_user(token)
    if _fetch_account_ids(token) - {user_id}:
        # Google and Apple share this sign-in, and the other account still needs it.
        logger.info("Kept a sign-in record that a second account uses")
        return
    key = settings.SUPABASE_SECRET_KEY
    try:
        response = httpx.delete(
            f"{settings.SUPABASE_URL}/auth/v1/admin/users/{supabase_uid}",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            timeout=IDENTITY_TIMEOUT_SECONDS,
        )
        if response.status_code != 404:  # 404: already gone
            response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.error("Could not delete a sign-in record: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not finish deleting your account. Please try again.")
    _identity_cache.pop(supabase_uid, None)


async def delete_sign_in(authorization: Optional[str], user_id: str) -> None:
    """Delete the Supabase Auth user behind `user_id`, which holds their email.

    Call only after require_owner() has accepted the same header.
    """
    if not settings.SUPABASE_SECRET_KEY:
        logger.warning("No Supabase secret key, so the sign-in record was not deleted")
        return
    await asyncio.to_thread(_delete_sign_in, (authorization or "").partition(" ")[2], user_id)


# ── Play tickets (WebSockets) ─────────────────────────────────────────────────
# Browsers can't set headers on a WebSocket, and a URL ends up in request logs,
# so the sign-in token itself must not go there. The app swaps it for a ticket
# that is only good for joining games. It is signed rather than stored, because
# the socket may land on a different server instance.

def _play_ticket_key() -> str:
    # Derived, so a ticket can never pass as a Supabase token signed with the same secret.
    return hashlib.sha256(b"forge-play-ticket:" + settings.SUPABASE_JWT_SECRET.encode()).hexdigest()


def create_play_ticket(user_id: str) -> dict:
    """Return a signed ticket proving `user_id` to the game sockets."""
    if not settings.SUPABASE_JWT_SECRET:
        raise HTTPException(status_code=503, detail="Play tickets are not configured.")
    claims = {"sub": user_id, "aud": _PLAY_TICKET_AUDIENCE, "exp": int(time.time()) + PLAY_TICKET_SECONDS}
    return {
        "ticket": pyjwt.encode(claims, _play_ticket_key(), algorithm="HS256"),
        "expires_in": PLAY_TICKET_SECONDS,
    }


def socket_identity_ok(user_id: str | None, ticket: str | None, need_ticket: bool = False) -> bool:
    """Whether a game socket may act as `user_id`.

    Until WS_REQUIRE_TICKET is on, app versions that don't send a ticket are
    let through as before. A ticket for a different account never is.
    `need_ticket` is for things those versions don't have.
    """
    if not user_id:
        return True  # guest
    if ticket and settings.SUPABASE_JWT_SECRET:
        try:
            claims = pyjwt.decode(
                ticket, _play_ticket_key(), algorithms=["HS256"], audience=_PLAY_TICKET_AUDIENCE
            )
            return claims.get("sub") == user_id
        except pyjwt.PyJWTError:
            pass  # expired or malformed: same as no ticket
    if settings.WS_REQUIRE_TICKET or need_ticket:
        return False
    logger.info("Game socket without a valid play ticket")
    return True
