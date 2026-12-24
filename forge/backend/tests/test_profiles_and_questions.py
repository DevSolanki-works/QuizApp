"""Saved balances after a server restart, and question sourcing."""

import asyncio

import pytest

from app.services import ai, profiles, quick_picks, tickets


def test_balance_is_restored_when_the_server_store_was_wiped(monkeypatch):
    saved = {"coins": 5000, "trophies": 310, "tickets_today": 7,
             "ad_tickets_used_today": 1, "last_ticket_date": "2026-01-01"}
    monkeypatch.setattr(profiles, "_fetch_saved_balances", lambda uid: saved, raising=False)
    after = profiles.apply_delta("u1", coins_delta=10)
    assert (after["coins"], after["trophies"]) == (5010, 310)
    assert tickets.get_or_reset_tickets("u1")["tickets_today"] == 7


def test_brand_new_player_gets_starter_balance(monkeypatch):
    monkeypatch.setattr(profiles, "_fetch_saved_balances", lambda uid: None, raising=False)
    assert profiles.get_profile("new")["coins"] == profiles.INITIAL_COINS


def test_general_knowledge_is_served_from_the_bank():
    qs = quick_picks.get_quick_pick_questions("General Knowledge")
    assert len({q.question for q in qs}) == 10


class _FakeModel:
    """Stands in for Gemini: returns each prepared reply in turn."""

    replies: list[str] = []
    configs: list = []

    def __init__(self, *_):
        pass

    def generate_content(self, prompt, generation_config=None):
        _FakeModel.configs.append(generation_config)
        return type("R", (), {"text": _FakeModel.replies.pop(0)})()


def test_cut_off_ai_reply_is_retried(monkeypatch):
    import json

    good = json.dumps(ai.FALLBACK_QUESTIONS)
    _FakeModel.replies, _FakeModel.configs = [good[:400], good], []
    monkeypatch.setattr(ai.genai, "GenerativeModel", _FakeModel)
    monkeypatch.setattr(ai.settings, "GEMINI_API_KEY", "test")
    qs = asyncio.run(ai.generate_questions("Anything"))
    assert len(qs) == 10
    assert _FakeModel.configs[0].max_output_tokens >= 4096
