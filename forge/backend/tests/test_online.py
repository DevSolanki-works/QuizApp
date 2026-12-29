"""How many people are here, for the duel screen."""

import pytest

from app.routers import duel_queue as routes
from app.services import duels, online, profiles
from tests.test_game_rooms import make_room, until


@pytest.fixture(autouse=True)
def _nobody():
    online._last_seen.clear()


def ask(client, who, ip="9.9.9.9"):
    r = client.post(f"/online?id={who}", headers={"X-Forwarded-For": ip})
    assert r.status_code == 200
    return r.json()


def queue(client, name, ip, extra="&proto=3"):
    return client.websocket_connect(
        f"/ws/duel/queue?user_id={name}&name={name}{extra}", headers={"X-Forwarded-For": ip}
    )


def test_counts_the_others_but_not_yourself(client):
    assert ask(client, "phone-aaa") == {"online": 0, "waiting": 0}
    assert ask(client, "phone-bbb")["online"] == 1
    assert ask(client, "phone-bbb")["online"] == 1  # asking again doesn't add anyone


def test_forgets_an_app_that_closed(client, monkeypatch):
    ask(client, "phone-aaa")
    online._last_seen["phone-aaa"] -= online.FRESH_SECONDS + 1
    assert ask(client, "phone-bbb")["online"] == 0
    assert list(online._last_seen) == ["phone-bbb"]


def test_older_apps_count_while_they_play_and_newer_ones_only_once(client):
    code = make_room(client, "Ana")
    with client.websocket_connect(f"/ws/{code}/Ana?proto=2") as ana, \
         client.websocket_connect(f"/ws/{code}/Ben?proto=3") as ben:
        until(ana, "PLAYER_JOINED"), until(ben, "PLAYER_JOINED")
        ask(client, "bens-phone")
        assert ask(client, "phone-ccc")["online"] == 2


def test_only_rivals_on_other_networks_are_announced(client):
    with queue(client, "Ana", "1.1.1.1") as ana:
        assert until(ana, "QUEUE_STATUS") == {"waiting": 1, "same_network": 0}
        assert ask(client, "phone-bbb", "2.2.2.2")["waiting"] == 1
        assert ask(client, "phone-ccc", "1.1.1.1")["waiting"] == 0
        with queue(client, "Ben", "1.1.1.1") as ben:
            assert until(ben, "QUEUE_STATUS") == {"waiting": 1, "same_network": 1}
            assert until(ana, "QUEUE_STATUS") == {"waiting": 1, "same_network": 1}


def test_practice_needs_no_coins_and_no_queue(client):
    profiles.apply_delta("Ana", coins_delta=-190)
    with queue(client, "Ana", "1.1.1.1") as sock:
        assert "25 coins" in until(sock, "ERROR")["message"]
    with queue(client, "Ana", "1.1.1.1", "&proto=3&practice=1") as sock:
        assert until(sock, "MATCH_FOUND")["is_bot"] is True
        assert not duels.duel_queue


def test_made_up_ids_are_limited(client, monkeypatch):
    monkeypatch.setattr(online, "MAX_TRACKED", 2)
    for i in range(4):
        ask(client, f"fake-phone-{i}")
    assert len(online._last_seen) == 2
    monkeypatch.setattr(routes, "is_rate_limited", lambda *a, **k: True)
    assert client.post("/online?id=phone-aaa").status_code == 429
