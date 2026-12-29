"""Messages from Settings > Send feedback, saved to Supabase (feedback).

Rows hold the message and the kind of device, never who sent it.
"""

from __future__ import annotations

import re

import httpx

from app.core.config import settings
from app.core.sanitize import sanitize_string

MAX_MESSAGE_LEN = 500

# Players include teenagers, so what could identify or reach someone isn't kept.
_PRIVATE = [
    (re.compile(r"\S+@\S+\.\w+"), "[email removed]"),
    (re.compile(r"(https?://|www\.)\S+", re.I), "[link removed]"),
    (re.compile(r"\+?\d(?:[\s().-]*\d){7,}"), "[number removed]"),
]


def clean_message(raw: str) -> str:
    """The message on one line, without contact details."""
    text = sanitize_string(" ".join(raw.split()), MAX_MESSAGE_LEN)
    for pattern, instead in _PRIVATE:
        text = pattern.sub(instead, text)
    return text[:MAX_MESSAGE_LEN]


async def save_feedback(mood: str, message: str, platform: str) -> bool:
    """Store one message. False if today's limit is reached. Raises httpx.HTTPError if it can't."""
    key = settings.supabase_server_key
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{settings.SUPABASE_URL}/rest/v1/rpc/feedback_save",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            json={"p_mood": mood, "p_message": message, "p_platform": platform},
        )
        response.raise_for_status()
        return response.json()
