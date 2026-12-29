"""Feedback from Settings: who can send it, what is kept, and how floods end."""

import httpx
import pytest

from app.core.limiter import network_of
from app.services import feedback

BODY = {"mood": "love", "message": "More cricket!", "platform": "android"}


@pytest.fixture
def kept(monkeypatch):
    rows = []

    async def save(*row):
        rows.append(row)
        return True
    monkeypatch.setattr(feedback, "save_feedback", save)
    return rows


def test_a_guest_can_send_feedback(client, kept):
    assert client.post("/feedback", json=BODY).json() == {"saved": True}
    assert client.post("/feedback", json={"mood": "bad"}).status_code == 200
    assert kept == [("love", "More cricket!", "android"), ("bad", "", "web")]


@pytest.mark.parametrize("change", [
    {"mood": "<script>"}, {"mood": None}, {"message": "x" * 1001}, {"message": {"a": 1}}, {"platform": "toaster"},
])
def test_junk_is_refused(client, kept, change):
    assert client.post("/feedback", json=BODY | change).status_code == 422
    assert kept == []


def test_a_flood_from_one_network_stops(client, kept):
    def send(ip):
        # Whatever the sender puts in front, Google adds the real address last.
        header = {"X-Forwarded-For": f"9.9.9.{len(kept)}, {ip}"}
        return client.post("/feedback", json=BODY, headers=header).status_code
    assert [send("1.2.3.4") for _ in range(11)] == [200] * 10 + [429]
    assert send("1.2.3.5") == 200
    assert [send(f"2001:db8::{n}") for n in range(1, 12)] == [200] * 10 + [429]


def test_networks():
    assert network_of("1.2.3.4") == "1.2.3.4"
    assert network_of("2001:db8::1") == network_of("2001:db8::ffff:1") != network_of("2001:db8:0:1::1")
    assert network_of("odd") == "odd"


@pytest.mark.parametrize("raw, kept_text", [
    ("Love it\n\nmore\tmaps\u202e\x00", "Love it more maps"),
    ("mail me at ana.b@example.com ok", "mail me at [email removed] ok"),
    ("call +91 98765-43210 now", "call [number removed] now"),
    ("see https://spam.example/x and www.spam.example", "see [link removed] and [link removed]"),
    ("I got 9 of 10 on 2026 cricket, 30 seconds is long", "I got 9 of 10 on 2026 cricket, 30 seconds is long"),
])
def test_what_is_kept(raw, kept_text):
    assert feedback.clean_message(raw) == kept_text


def test_long_messages_are_cut():
    assert len(feedback.clean_message("é" * 900)) == 500
    assert len(feedback.clean_message("a@b.co " * 100)) <= 500


def test_player_is_told_when_it_was_not_saved(client, monkeypatch):
    async def fail(*_):
        raise httpx.ConnectError("down")

    async def full(*_):
        return False
    monkeypatch.setattr(feedback, "save_feedback", fail)
    assert client.post("/feedback", json=BODY).status_code == 503
    monkeypatch.setattr(feedback, "save_feedback", full)
    assert client.post("/feedback", json=BODY).status_code == 429
