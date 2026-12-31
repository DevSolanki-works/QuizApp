"""How often each video link (/get?from=NAME on the website) is opened.

Only a total per link and day is kept, in Supabase (link_taps), never who opened it.
"""

import logging

import httpx
from fastapi import APIRouter, Query, Response

from app.core.config import settings
from app.core.limiter import is_rate_limited

logger = logging.getLogger(__name__)
router = APIRouter()


async def count_tap(link: str) -> None:
    key = settings.supabase_server_key
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{settings.SUPABASE_URL}/rest/v1/rpc/link_tap",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            json={"p_link": link},
        )
        response.raise_for_status()


@router.post("/link-tap", status_code=204)
async def link_tap(link: str = Query(pattern=r"^[a-z0-9_-]{1,30}$")):
    """Count one. The page has already moved on to the store, so nobody waits for the answer."""
    # One limit for everyone together, so no address has to be remembered.
    if not is_rate_limited("everyone", action="link_tap"):
        try:
            await count_tap(link)
        except httpx.HTTPError as exc:
            logger.error("Could not count a link tap: %s", type(exc).__name__)
    return Response(status_code=204)
