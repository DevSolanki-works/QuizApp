"""
sources.py — finds text about a topic on Wikipedia, for the AI to write from.

The cheap model mixes up names and events when it writes from memory, and asking
it to check itself doesn't help: it makes the same mistake twice. Reading is free,
and the text adds about 2 paise worth of tokens to a quiz.

Only the topic or page titles are sent, never a player's name or id. When nothing fits, or
Wikipedia is slow or down, the text is empty and the AI writes from memory.
"""

import asyncio
import logging
import random
import re
from typing import Any

import httpx

from app.core.config import settings
from app.services.bank import Covered

logger = logging.getLogger(__name__)

API = "https://en.wikipedia.org/w/api.php"
SECONDS = 2.5  # players are waiting
PAGES = 6
PAGES_FOUND = 3  # when they come from a search
USED_UP = 20  # questions after which the topic's own page has little new to tell
TEXT_LENGTH = 10_000  # letters, about 2,500 tokens
SHORTEST_PARAGRAPH = 120

# Sections about the business around a topic, or about nothing: dull questions.
_SKIPPED = re.compile(
    r"references|notes|footnotes|citations|sources|bibliography|further reading|external links|see also|"
    r"reception|critical res|ratings|broadcast|distribution|home media|release|syndication|merchandise|"
    r"translations|sales|remaster|awards and nom|box office|marketing|popular culture|adaptations|in (other )?media|^production|filming|casting|conception|historiography|explanatory", re.I)
_HEADING = re.compile(r"^(==+)\s*(.*?)\s*==+$")


def paragraphs(extract: str) -> list[str]:
    """The useful paragraphs of a page, each starting with its section's name."""
    found, heading, skipped_at = [], "", 0
    for line in extract.split("\n"):
        line = line.strip()
        if match := _HEADING.match(line):
            depth, heading = len(match[1]), match[2]
            if skipped_at and depth > skipped_at:
                continue  # inside a skipped section
            skipped_at = depth if _SKIPPED.search(heading) else 0
        elif not skipped_at and len(line) >= SHORTEST_PARAGRAPH:
            found.append(f"[{heading}] {line}" if heading else line)
    return found


def choose(pages: list[tuple[str, str]], covered: Covered) -> str:
    """
    Pick paragraphs up to TEXT_LENGTH, from (title, extract) pairs, best page first.

    The pages take turns, so that a long one doesn't fill the quiz. Each gives its
    opening first and then others at random, so that a second quiz is written from
    other parts. Sentences about facts that were already asked for are left out,
    so the AI can't ask for them again.
    """
    piles = []
    for title, extract in pages:
        opening, rest = paragraphs(extract)[:1], paragraphs(extract)[1:]
        piles.append((title, opening + random.sample(rest, len(rest)), []))
    used = 0
    while any(waiting for _, waiting, _ in piles):
        for _, waiting, drawn in piles:
            while waiting:
                text = waiting.pop(0)
                if used + len(text) > TEXT_LENGTH:
                    continue
                text = " ".join(s for s in re.split(r"(?<=[.!?]) +", text) if not covered.tells(s))
                if len(text) >= SHORTEST_PARAGRAPH:
                    drawn.append(text)
                    used += len(text)
                    break
    return "\n".join("\n".join([f"# {title}", *drawn]) for title, _, drawn in piles if drawn)


async def _query(client: httpx.AsyncClient, **params: Any) -> dict[str, Any]:
    response = await client.get(API, params={"action": "query", "format": "json", "formatversion": 2, **params})
    response.raise_for_status()
    return response.json()["query"]


async def _extract(client: httpx.AsyncClient, title: str) -> tuple[str, str]:
    page = (await _query(client, prop="extracts", explaintext=1, redirects=1, titles=title))["pages"][0]
    return title, page.get("extract", "")


async def _search(client: httpx.AsyncClient, topic: str) -> list[str]:
    """The topic's own page and pages with its name in their title."""
    if not re.search("[a-z]", topic, re.I):
        return []  # the English Wikipedia finds the wrong pages for Hindi and other scripts
    hits = [h["title"] for h in (await _query(client, list="search", srsearch=topic, srlimit=8))["search"]]
    hits = [h for h in hits if "(disambiguation)" not in h]
    name = re.sub(r" \(.*\)$", "", hits[0]).casefold() if hits else ""
    return hits[:1] + [h for h in hits[1:] if name in h.casefold()][:PAGES_FOUND - 1]


async def find(topic: str, covered: Covered, titles: list[str]) -> str:
    """
    Return text about the topic, or "" when there is none in time.

    `titles` are the pages at the heart of the topic, its own page first and then
    from best to least known. Those asked about least are read, so quizzes move
    through the whole topic without leaving it. Without titles, Wikipedia is
    searched for the topic's own page only: pages "related" to that one were
    about TV actors for the Mahabharata and graphics cards for graphic design.
    """
    if len(covered.lines) >= USED_UP and len(titles) > PAGES:
        titles = titles[1:]  # the topic's own page has little new left
    chosen = sorted(titles, key=covered.mentions)[:PAGES]  # equal ones stay in order
    try:
        async with asyncio.timeout(SECONDS), httpx.AsyncClient(headers={"User-Agent": settings.WIKIPEDIA_USER_AGENT}) as client:
            pages = await asyncio.gather(*(_extract(client, t) for t in chosen or await _search(client, topic)))
            return choose(pages, covered)
    except (TimeoutError, httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as e:
        logger.warning("No source text for '%s': %s: %s", topic, type(e).__name__, e)
        return ""
