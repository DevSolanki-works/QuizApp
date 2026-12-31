"""
Forge — AI Trivia Showdown
FastAPI application entry point.
"""
import asyncio
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import http as http_router
from app.routers import websocket as ws_router          # Milestone 5
from app.routers import auth as auth_router            # Milestone 17
from app.routers import duel_queue as duel_queue_router   # Duel Phase 2 (1v1 queue)
from app.routers import push as push_router               # Push notifications
from app.routers import friends as friends_router
from app.routers import feedback as feedback_router
from app.routers import links as links_router
from app.core.config import settings
from app.services import ai

logger = logging.getLogger(__name__)

# ── Firebase Admin init (push notifications) ──────────────────────────────
# Guarded so a missing/empty credential (e.g. local dev without the secret)
# disables push silently rather than crashing the whole backend — every
# push-send call checks firebase_admin._apps before attempting to send.
if settings.FIREBASE_SERVICE_ACCOUNT_JSON:
    try:
        import firebase_admin
        from firebase_admin import credentials

        if not firebase_admin._apps:
            cred_dict = json.loads(settings.FIREBASE_SERVICE_ACCOUNT_JSON)
            firebase_admin.initialize_app(credentials.Certificate(cred_dict))
            logger.info("Firebase Admin initialized — push notifications enabled")
    except Exception as exc:
        logger.error("Firebase Admin init failed — push notifications disabled: %s", exc)
else:
    logger.warning("FIREBASE_SERVICE_ACCOUNT_JSON not set — push notifications disabled")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Balance reads and saves wait on the network in threads. Python's default
    # on one CPU is 5 threads, so one full room would hold up everyone else.
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(max_workers=32))
    # Get this ready for the first AI quiz while already answering players.
    loading = asyncio.create_task(ai.load_sdk()) if settings.ANTHROPIC_API_KEY else None
    yield
    if loading:
        loading.cancel()


app = FastAPI(
    lifespan=lifespan,
    title="Forge — AI Trivia Showdown",
    description="Real-time multiplayer AI quiz game backend",
    version="0.5.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(http_router.router, tags=["rooms"])
# Duel queue MUST register before the generic room WS — otherwise
# /ws/{room_code}/{player_name} captures /ws/duel/queue as room "duel".
app.include_router(duel_queue_router.router, tags=["duel"])        # Duel Phase 2
app.include_router(ws_router.router, tags=["websocket"])  # Milestone 5
app.include_router(auth_router.router, prefix="/auth", tags=["auth"])  # Milestone 17
app.include_router(push_router.router, tags=["push"])       # Push notifications
app.include_router(friends_router.router, prefix="/friends", tags=["friends"])
app.include_router(feedback_router.router, tags=["feedback"])
app.include_router(links_router.router, tags=["links"])
