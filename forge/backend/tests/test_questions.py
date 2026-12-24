"""Question sourcing."""

import asyncio

from app.services import ai, quick_picks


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
