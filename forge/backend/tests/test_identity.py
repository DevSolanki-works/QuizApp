"""Who may act as an account: REST bearer tokens and game-socket play tickets."""

import time

import httpx
import jwt as pyjwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.core import state
from app.core.config import settings
from app.services import identity

KEY = ec.generate_private_key(ec.SECP256R1())
IDENTITIES = {
    "uuid-ana": [{"provider": "google", "id": "ana"}],
    "uuid-ben": [{"provider": "google", "id": "ben"}, {"provider": "apple", "id": "ben-apple"}],
    "uuid-eve": [{"provider": "email", "id": "ana"}],
}


@pytest.fixture(autouse=True)
def supabase(monkeypatch):
    """Stand in for Supabase Auth; returns the list of identity lookups made."""

    class Jwks:
        def get_signing_key_from_jwt(self, token):
            return type("K", (), {"key": KEY.public_key()})

    lookups = []

    def get(url, headers, timeout):
        claims = pyjwt.decode(headers["Authorization"][7:], options={"verify_signature": False})
        lookups.append(claims["sub"])
        body = {"identities": IDENTITIES[claims["sub"]]}
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(identity, "_get_jwks_client", Jwks)
    monkeypatch.setattr(identity.httpx, "get", get)
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", "test-secret-test-secret-test-secret")
    monkeypatch.setattr(settings, "WS_REQUIRE_TICKET", False)
    identity._identity_cache.clear()
    return lookups


def bearer(sub, key=KEY, ttl=600, **claims):
    payload = {"sub": sub, "aud": "authenticated", "exp": time.time() + ttl, **claims}
    return {"Authorization": "Bearer " + pyjwt.encode(payload, key, algorithm="ES256")}


def sync(client, user_id, headers):
    body = {"user_id": user_id, "coins": 5, "trophies": 5}
    return client.post("/economy/sync", json=body, headers=headers).status_code


def test_own_account_is_accepted_and_looked_up_once(client, supabase):
    assert sync(client, "ana", bearer("uuid-ana")) == 200
    assert sync(client, "ana", bearer("uuid-ana")) == 200
    assert supabase == ["uuid-ana"]


def test_linked_apple_account_is_accepted(client):
    assert sync(client, "apple:ben-apple", bearer("uuid-ben")) == 200


def test_editing_your_own_metadata_does_not_make_you_someone_else(client):
    forged = bearer("uuid-ben", user_metadata={"sub": "ana"}, app_metadata={"provider": "google"})
    assert sync(client, "ana", forged) == 403


def test_email_sign_up_owns_no_player_account(client):
    assert sync(client, "ana", bearer("uuid-eve", user_metadata={"sub": "ana"})) == 403


def test_bad_tokens_are_rejected(client):
    assert sync(client, "ana", {}) == 401
    assert sync(client, "ana", bearer("uuid-ana", ttl=-5)) == 401
    assert sync(client, "ana", bearer("uuid-ana", key=ec.generate_private_key(ec.SECP256R1()))) == 401


def test_supabase_outage_is_not_reported_as_a_bad_sign_in(client, monkeypatch):
    def down(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(identity.httpx, "get", down)
    assert sync(client, "ana", bearer("uuid-ana")) == 503


# ── Game sockets ──────────────────────────────────────────────────────────────

def ticket(client, user_id, sub):
    r = client.post("/play-ticket", json={"user_id": user_id}, headers=bearer(sub))
    assert r.status_code == 200
    return r.json()["ticket"]


def join(client, query, code=None, name="Ana"):
    """Connect to a room and return the first message."""
    code = code or client.post("/rooms/create", json={"host_name": "Ana"}).json()["room_code"]
    with client.websocket_connect(f"/ws/{code}/{name}{query}") as sock:
        return sock.receive_json()


def test_ticket_is_only_issued_for_your_own_account(client):
    r = client.post("/play-ticket", json={"user_id": "ana"}, headers=bearer("uuid-ben"))
    assert r.status_code == 403


def test_older_apps_without_a_ticket_still_get_in_until_enforced(client, monkeypatch):
    assert join(client, "?user_id=ana")["type"] == "PLAYER_JOINED"
    monkeypatch.setattr(settings, "WS_REQUIRE_TICKET", True)
    assert join(client, "?user_id=ana")["type"] == "ERROR"
    assert join(client, "?user_id=ana&ticket=junk")["type"] == "ERROR"


def test_ticket_for_another_account_is_always_refused(client):
    bens = ticket(client, "ben", "uuid-ben")
    assert join(client, f"?user_id=ana&ticket={bens}")["type"] == "ERROR"


@pytest.mark.parametrize("enforced", [False, True])
def test_ticket_and_guests_work_either_way(client, monkeypatch, enforced):
    monkeypatch.setattr(settings, "WS_REQUIRE_TICKET", enforced)
    mine = ticket(client, "ana", "uuid-ana")
    assert join(client, f"?user_id=ana&ticket={mine}")["type"] == "PLAYER_JOINED"
    assert join(client, "")["type"] == "PLAYER_JOINED"


def test_expired_ticket_counts_as_no_ticket(client, monkeypatch):
    monkeypatch.setattr(identity, "PLAY_TICKET_SECONDS", -5)
    old = ticket(client, "ana", "uuid-ana")
    monkeypatch.setattr(settings, "WS_REQUIRE_TICKET", True)
    assert join(client, f"?user_id=ana&ticket={old}")["type"] == "ERROR"


def test_guest_cannot_take_a_disconnected_players_seat_once_enforced(client, monkeypatch):
    from app.models.quiz import Player

    monkeypatch.setattr(settings, "WS_REQUIRE_TICKET", True)
    code = client.post("/rooms/create", json={"host_name": "Ana"}).json()["room_code"]
    state.rooms[code].players["Ana"] = Player(name="Ana", user_id="ana")
    assert join(client, "", code)["type"] == "ERROR"
    assert join(client, f"?user_id=ana&ticket={ticket(client, 'ana', 'uuid-ana')}", code)["type"] == "PLAYER_JOINED"


def test_duel_queue_checks_the_ticket(client, monkeypatch):
    monkeypatch.setattr(settings, "WS_REQUIRE_TICKET", True)
    with client.websocket_connect("/ws/duel/queue?user_id=ana&name=Ana") as sock:
        assert sock.receive_json()["type"] == "ERROR"
    mine = ticket(client, "ana", "uuid-ana")
    with client.websocket_connect(f"/ws/duel/queue?user_id=ana&name=Ana&ticket={mine}") as sock:
        assert sock.receive_json()["type"] == "QUEUE_STATUS"


def test_server_only_tables_use_the_secret_key_when_set(monkeypatch):
    from app.services import push

    monkeypatch.setattr(settings, "SUPABASE_SECRET_KEY", "")
    assert push._headers()["apikey"] == settings.SUPABASE_ANON_KEY
    monkeypatch.setattr(settings, "SUPABASE_SECRET_KEY", "sb_secret_x")
    assert push._headers()["apikey"] == "sb_secret_x"


@pytest.fixture
def deletions(monkeypatch):
    """Turn on the secret key and return the account deletions that Supabase was sent."""
    sent = []

    def respond(url, status):
        sent.append(url.split(settings.SUPABASE_URL)[1])
        return httpx.Response(status, request=httpx.Request("DELETE", url))

    async def delete_token(self, url, headers, params):
        return respond(f"{url}?user_id={params['user_id']}", 204)

    monkeypatch.setattr(settings, "SUPABASE_SECRET_KEY", "sb_secret_x")
    monkeypatch.setattr(httpx.AsyncClient, "delete", delete_token)
    monkeypatch.setattr(httpx, "delete", lambda url, headers, timeout: respond(url, sent_status[0]))
    sent_status = [200]
    return sent, sent_status


def delete_account(client, user_id, headers):
    return client.post("/account/delete", json={"user_id": user_id}, headers=headers).status_code


def test_deleting_an_account_removes_the_device_token_and_sign_in(client, deletions):
    sent, _ = deletions
    assert delete_account(client, "ana", bearer("uuid-ana")) == 200
    assert sent == ["/rest/v1/push_tokens?user_id=eq.ana", "/auth/v1/admin/users/uuid-ana"]
    assert "uuid-ana" not in identity._identity_cache


def test_deleting_one_of_two_linked_accounts_keeps_the_shared_sign_in(client, deletions):
    sent, _ = deletions
    assert delete_account(client, "ben", bearer("uuid-ben")) == 200
    assert sent == ["/rest/v1/push_tokens?user_id=eq.ben"]


def test_nobody_can_delete_someone_elses_account(client, deletions):
    sent, _ = deletions
    assert delete_account(client, "ana", bearer("uuid-ben")) == 403
    assert sent == []


def test_a_failed_sign_in_deletion_is_reported_so_the_player_can_retry(client, deletions):
    sent, status = deletions
    status[0] = 500
    assert delete_account(client, "ana", bearer("uuid-ana")) == 503
    status[0] = 200
    assert delete_account(client, "ana", bearer("uuid-ana")) == 200
