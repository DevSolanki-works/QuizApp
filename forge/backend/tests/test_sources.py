"""Text from Wikipedia for the AI to write from."""

import asyncio
from types import SimpleNamespace

import httpx
import pytest

from app.services import ai, bank, sources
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
        if params.get("prop") == "info|pageprops":
            found = [{"title": t, "length": 9999} if t in pages else {"title": t, "missing": True}
                     for t in params["titles"].split("|")]
            return httpx.Response(200, json={"query": {"pages": found}})
        if "srsearch" in params:
            return httpx.Response(200, json={"query": {"search": [{"title": t} for t in pages]}})
        return httpx.Response(200, json={"query": {"pages": [{"extract": pages[params["titles"]]}]}})

    real = httpx.AsyncClient
    monkeypatch.setattr(sources.httpx, "AsyncClient",
                        lambda **kwargs: real(transport=httpx.MockTransport(answer), **kwargs))
    return pages, requests


def find(topic="Forge", known=(), titles=()):
    return asyncio.run(sources.find(topic, bank.Covered(topic, list(known)), list(titles)))


def headings(text):
    return [line[2:] for line in text.split("\n") if line.startswith("# ")]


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


def test_only_the_topics_own_pages_are_read_and_no_related_ones(wikipedia):
    pages, requests = wikipedia
    pages.update({"Forge": PAGE, "Anvil": f"The Forge anvil. Forge, Forge. {LONG}"})
    assert headings(find(known=["What burns? → Coal"])) == ["Forge"]


def test_quizzes_move_through_all_parts_of_the_core_pages(wikipedia):
    pages, requests = wikipedia
    core = ["Forge"] + [f"{i}{kind}" for kind in ("Font", "Colour", "Logo", "Poster", "Person", "Tool") for i in range(3)]
    pages.update({n: f"The {n}. {LONG}" for n in core})
    first = headings(find(titles=core + ["Made up page"]))
    assert first[0] == "Forge" and len(first) == sources.PAGES
    assert not any("srsearch" in r.url.params for r in requests)
    known = [f"What about {title}, number {i}? → Iron{i}" for title in first for i in range(4)]
    later = headings(find(known=known, titles=core))
    assert len(later) == sources.PAGES and not set(later) & set(first)
    assert len({title[1:] for title in later}) == sources.PAGES


def test_the_parts_of_a_page_that_name_the_topic_come_first():
    page = "\n".join([f"Modernism. {LONG}"] + [f"Paintings {i}. {LONG}" for i in range(60)] + [f"Graphic design. {LONG}"])
    text = sources.choose([("Modernism", page)], bank.Covered("graphic design", []))
    assert text.split("\n")[2].startswith("Graphic design.")


def test_a_series_about_the_story_is_not_the_story(wikipedia):
    pages, _ = wikipedia
    pages.update({n: f"The {n}. {LONG}" for n in ("Mahabharata", "Mahabharata (TV series)", "Karna")})
    assert headings(find("Mahabharat", titles=list(pages))) == ["Mahabharata", "Karna"]


def test_a_long_page_does_not_fill_the_text():
    long = "\n".join(f"Paragraph {i}. {LONG}" for i in range(200))
    text = sources.choose([("Shiva", long), ("Vishnu", long), ("Durga", long)], bank.Covered("Gods", []))
    counts = [part.count("Paragraph") for part in text.split("# ")[1:]]
    assert len(counts) == 3 and max(counts) - min(counts) <= 1


def test_facts_already_asked_for_are_left_out():
    page = f"Vidura argued that blind Dhritarashtra could not rule. Yama was the stray dog. {LONG}"
    covered = bank.Covered("Mahabharat", ["Who argued that the blind Dhritarashtra could not rule? → Vidura"])
    text = sources.choose([("Mahabharata", page)], covered)
    assert "Vidura" not in text and "Yama was the stray dog." in text


def test_long_pages_are_cut_and_differ_from_quiz_to_quiz():
    page = "\n".join(f"Paragraph {i}. {LONG}" for i in range(200))
    texts = {sources.choose([("Forge", page)], bank.Covered("Forge", [])) for _ in range(5)}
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
    async def find(topic, covered, titles):
        return f"# {topic}\nIts capital is Zed."

    monkeypatch.setattr(ai.sources, "find", find)
    requests, replies = claude
    replies.append([quiz()])
    assert len(write("Zedland")) == 10
    assert "\n\nSOURCE TEXT" in requests[0] and requests[0].endswith("Its capital is Zed.")


@pytest.mark.parametrize("reply, stop, pages", [
    ("Mahabharata\n- Arjuna\nKarna\nKarna\n\nBhishma\nDraupadi\n", "end_turn",
     ["Mahabharata", "Arjuna", "Karna", "Bhishma", "Draupadi"]),
    ("I can't help with that.", "end_turn", []),
    ("A\nB\nC\nD\nE\nF", "refusal", []),
], ids=["list", "apology", "refusal"])
def test_the_ai_lists_the_pages_of_a_topic_once(monkeypatch, reply, stop, pages):
    calls = []

    async def create(**request):
        calls.append(request)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=reply)], stop_reason=stop)

    monkeypatch.setattr(ai, "_pages", {})
    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    assert asyncio.run(ai.core_pages(client, "Mahabharat")) == pages
    assert asyncio.run(ai.core_pages(client, "mahabharat ")) == pages
    assert len(calls) == (1 if pages else 2)
