"""Feedback from the app. Open to guests: people who don't like Forge rarely sign in."""

import logging
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.limiter import extract_real_ip, is_rate_limited, network_of
from app.services import feedback

logger = logging.getLogger(__name__)
router = APIRouter()


class FeedbackRequest(BaseModel):
    mood: Literal["love", "okay", "bad"]
    message: str = Field(default="", max_length=2 * feedback.MAX_MESSAGE_LEN)
    platform: Literal["android", "ios", "web"] = "web"


@router.post("/feedback")
async def send_feedback(body: FeedbackRequest, request: Request):
    """Save what a player thinks of Forge, without saying who they are."""
    if is_rate_limited(network_of(extract_real_ip(request)), action="feedback"):
        raise HTTPException(status_code=429, detail="Too many messages. Please try again later.")
    try:
        saved = await feedback.save_feedback(body.mood, feedback.clean_message(body.message), body.platform)
    except httpx.HTTPError as exc:
        logger.error("Could not save feedback: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Could not save your feedback. Please try again.")
    if not saved:
        logger.warning("Feedback limit for today reached")
        raise HTTPException(status_code=429, detail="Too many messages. Please try again later.")
    return {"saved": True}
