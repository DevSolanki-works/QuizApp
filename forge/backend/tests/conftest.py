"""Shared fixtures: isolated profile store, fast round timers, no network."""

import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="forge-tests-")
os.environ["PROFILE_STORE_PATH"] = os.path.join(_TMP, "data", "profiles.json")
os.environ["ANTHROPIC_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from app.core import state
from app.routers import websocket as ws


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch):
    """Every test starts with no rooms, no rate limits and no saved profiles."""
    from app.core.config import settings
    from app.services import daily, saved_duels
    from app.services.duels import duel_queue

    state.rooms.clear()
    state.quiz_rate_limits.clear()
    duel_queue.clear()
    saved_duels._local.clear()
    daily._local_questions.clear()
    daily._local_results.clear()
    daily._local_rescues.clear()
    monkeypatch.setattr(daily, "_loaded", None)
    monkeypatch.setattr(settings, "DAILY_CHALLENGE", True)
    monkeypatch.setattr(settings, "SAVED_DUELS", True)
    store = os.environ["PROFILE_STORE_PATH"]
    if os.path.exists(store):
        os.remove(store)
    monkeypatch.setattr(ws, "ANSWER_REVEAL_SECONDS", 0.3)
    monkeypatch.setattr(ws, "INTERMISSION_LEADERBOARD_SECONDS", 0.1)
    monkeypatch.setattr(ws, "DUEL_VS_SECONDS", 0.1)
    yield


@pytest.fixture
def client():
    import main

    with TestClient(main.app) as c:
        yield c
