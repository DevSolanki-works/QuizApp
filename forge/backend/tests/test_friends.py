"""Friends without a database. The rest is in test_wallet_database.py and supabase/tests/after_10.sql."""

import pytest

from app.core.config import settings
from app.routers import friends as friends_router
from app.services import friends

PATHS = ["", "/ask", "/accept", "/remove", "/new-code"]
BODY = {"user_id": "ana", "code": "ABCD2345", "id": 1}


@pytest.mark.parametrize("path", PATHS)
def test_friends_need_the_account(client, monkeypatch, path):
    monkeypatch.setattr(settings, "FRIENDS", True)
    assert client.post(f"/friends{path}", json=BODY).status_code == 401


@pytest.mark.parametrize("path", PATHS)
def test_friends_can_be_switched_off(client, path):
    assert client.post(f"/friends{path}", json=BODY).status_code == 404


def test_codes_cannot_be_tried_endlessly(client, monkeypatch):
    async def owner(authorization, user_id):
        assert user_id == "ana"
    monkeypatch.setattr(friends_router, "require_owner", owner)
    monkeypatch.setattr(friends, "ask", lambda user_id, code: {"result": "unknown"})
    monkeypatch.setattr(settings, "FRIENDS", True)
    answers = [client.post("/friends/ask", json=BODY).status_code for _ in range(11)]
    assert answers == [200] * 10 + [429]
