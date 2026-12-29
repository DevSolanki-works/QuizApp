"""Text from Wikipedia for the AI to write from."""

import asyncio

import httpx
import pytest

from app.services import ai, sources
from tests.test_questions import claude, quiz, write  # noqa: F401  (claude is a fixture)

LONG = "This sentence is long enough to count as a real paragraph of the page, because short lines are only labels. " * 2
PAGE = f"Opening. {LONG}\n== Plot ==\nPlot. {LONG}\nshort\n== Reception ==\nReviews. {LONG}\n=== Awards ===\nPrizes. {LONG}\n== Cast ==\nCast. {LONG}"


@pytest.fixture
def wikipedia(monkeypatch):
    """Fake Wikipedia: {title: text}, in the order the search finds them. Returns the requests."""
    pages, requests = {}, []

    def answer(request):
        requests.append(request)
        params = request.url.params
        if pages.get("status"):
            return httpx.Response(pages["status"])
        if "srsearch" in params:
            return httpx.Response(200, json={"query": {"search": [{"title": t} for t in pages]}})
        return httpx.Response(200, json={"query": {"pages": [{"extract": pages[params["titles"]]}]}})

    real = httpx.AsyncClient
    monkeypatch.setattr(sources.httpx, "AsyncClient",
                        lambda **kwargs: real(transport=httpx.MockTransport(answer), **kwargs))
    return pages, requests


def find(topic="Forge"):
    return asyncio.run(sources.find(topic))


def test_the_useful_parts_of_a_page_are_kept():
    starts = [p.split(". ")[0] for p in sources.paragraphs(PAGE)]
    assert starts == ["Opening", "[Plot] Plot", "[Cast] Cast"]


def test_other_pages_count_only_when_they_are_about_the_same_thing(wikipedia):
    pages, requests = wikipedia
    pages.update({"Forge (game)": PAGE, "Forge (disambiguation)": PAGE, "Blacksmith": PAGE,
                  "List of Forge characters": f"Characters. {LONG}"})
    text = find()
    assert [line for line in text.split("\n") if line.startswith("# ")] == ["# Forge (game)", "# List of Forge characters"]
    assert all("Forge" in r.headers["user-agent"] for r in requests)


def test_long_pages_are_cut_and_differ_from_quiz_to_quiz():
    page = "\n".join(f"Paragraph {i}. {LONG}" for i in range(200))
    texts = {sources.choose([("Forge", page)]) for _ in range(5)}
    assert len(texts) == 5
    assert all(len(t) < sources.TEXT_LENGTH * 1.1 and "Paragraph 0." in t for t in texts)


@pytest.mark.parametrize("found", [{}, {"status": 429}, {"Forge": ""}], ids=["no page", "refused", "empty page"])
def test_without_a_page_there_is_no_text(wikipedia, found):
    wikipedia[0].update(found)
    assert find() == ""


def test_other_scripts_are_not_looked_up(wikipedia):
    wikipedia[0]["Pradeep Rawat (actor)"] = PAGE
    assert find("महाभारत") == "" and not wikipedia[1]


def test_the_ai_writes_from_the_text(claude, monkeypatch):  # noqa: F811
    async def find(topic):
        return f"# {topic}\nIts capital is Zed."

    monkeypatch.setattr(ai.sources, "find", find)
    requests, replies = claude
    replies.append([quiz()])
    assert len(write("Zedland")) == 10
    assert requests[0].startswith("TOPIC: Zedland\n\nSOURCE TEXT") and requests[0].endswith("Its capital is Zed.")
