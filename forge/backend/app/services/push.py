"""
services/push.py — Firebase Cloud Messaging device tokens for Forge.

Stores each signed-in user's current FCM device token in Supabase
(push_tokens table, server-key REST access). Nothing sends a push at the
moment: the only sender was Challenge a Friend, which has been removed.
"""

from __future__ import annotations

import httpx

from app.core.config import settings

_TABLE = "push_tokens"


def _headers() -> dict[str, str]:
    return {
        "apikey": settings.supabase_server_key,
        "Authorization": f"Bearer {settings.supabase_server_key}",
        "Content-Type": "application/json",
    }


def _rest_url() -> str:
    return f"{settings.SUPABASE_URL}/rest/v1/{_TABLE}"


async def register_token(user_id: str, fcm_token: str) -> None:
    """Upsert a user's current device token — latest sign-in wins."""

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            _rest_url(),
            headers={**_headers(), "Prefer": "resolution=merge-duplicates"},
            params={"on_conflict": "user_id"},
            json={"user_id": user_id, "fcm_token": fcm_token},
        )
        resp.raise_for_status()
