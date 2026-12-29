"""
sources.py — finds text about a topic on Wikipedia, for the AI to write from.

The cheap model mixes up names and events when it writes from memory, and asking
it to check itself doesn't help: it makes the same mistake twice. Reading is free,
and the text adds about 2 paise worth of tokens to a quiz.

Only the topic is sent, never a player's name or id. When nothing fits, or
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
PAGES = 3
RELATED_PAGES = 4  # more to read, once the topic has questions already
USED_UP = 20  # questions after which the topic's own pages have little new to tell
TEXT_LENGTH = 10_000  # letters, about 2,500 tokens
SHORTEST_PARAGRAPH = 120

# Sections about the business around a topic, or about nothing: dull questions.
_SKIPPED = re.compile(
    r"references|notes|footnotes|citations|sources|bibliography|further reading|external links|see also|"
    r"reception|critical res|ratings|broadcast|distribution|home media|release|syndication|merchandise|"
    r"translations|sales|remaster|awards and nom|box office|marketing|^production|filming|casting|conception|historiography|explanatory", re.I)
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

    The first page's opening is always in. The rest is drawn at random, so that a
    second quiz on the same topic is written from other parts. Sentences about facts
    that were already asked for are left out, so the AI can't ask for them again.
    """
    drawn, used = [], 0
    pool = [(p, i, text) for p, (_, extract) in enumerate(pages) for i, text in enumerate(paragraphs(extract))]
    opening, rest = pool[:1], pool[1:]
    random.shuffle(rest)
    for p, i, text in opening + rest:
        if used + len(text) > TEXT_LENGTH:
            continue
        text = " ".join(s for s in re.split(r"(?<=[.!?]) +", text) if not covered.tells(s))
        if len(text) >= SHORTEST_PARAGRAPH:
            drawn.append((p, i, text))
            used += len(text)
    parts, page = [], None
    for p, _, text in sorted(drawn):
        if p != page:
            page = p
            parts.append(f"# {pages[p][0]}")
        parts.append(text)
    return "\n".join(parts)


async def _query(client: httpx.AsyncClient, **params: Any) -> dict[str, Any]:
    response = await client.get(API, params={"action": "query", "format": "json", "formatversion": 2, **params})
    response.raise_for_status()
    return response.json()["query"]


async def _extract(client: httpx.AsyncClient, title: str) -> tuple[str, str]:
    page = (await _query(client, prop="extracts", explaintext=1, redirects=1, titles=title))["pages"][0]
    return title, page.get("extract", "")


async def _related(client: httpx.AsyncClient, title: str, name: str, covered: Covered) -> list[str]:
    """Pages around a page, such as a show's characters and episodes, least asked about first."""
    found = (await _query(client, list="search", srsearch=f'morelikethis:{title} "{name}"', srlimit=30))["search"]
    titles = [h["title"] for h in found if not h["title"].startswith("List of")]
    return sorted(titles, key=lambda t: (covered.mentions(t), random.random()))


async def find(topic: str, covered: Covered) -> str:
    """
    Return text about the topic, or "" when there is none in time.

    Once the topic has questions, its own page soon runs out of new facts, so
    related pages are read too.
    """
    if not re.search("[a-z]", topic, re.I):
        return ""  # the English Wikipedia finds the wrong pages for Hindi and other scripts
    try:
        async with asyncio.timeout(SECONDS), httpx.AsyncClient(headers={"User-Agent": settings.WIKIPEDIA_USER_AGENT}) as client:
            hits = [h["title"] for h in (await _query(client, list="search", srsearch=topic, srlimit=8))["search"]]
            hits = [h for h in hits if "(disambiguation)" not in h]
            if not hits:
                return ""
            # Other pages only count when they are about the same thing.
            name = re.sub(r" \(.*\)$", "", hits[0]).casefold()
            titles = hits[:1] + [h for h in hits[1:] if name in h.casefold()][:PAGES - 1]
            related = []
            if covered.lines:
                related = [t for t in await _related(client, hits[0], name, covered) if t not in titles]
            pages = await asyncio.gather(*(_extract(client, t) for t in titles + related[:RELATED_PAGES + 2]))
            # A related page that hardly names the topic is about something else.
            own, others = pages[:len(titles)], pages[len(titles):]
            others = [p for p in others if p[1].casefold().count(name) >= 3][:RELATED_PAGES]
            if len(covered.lines) >= USED_UP and len(others) >= 2:
                own = []
            return choose(own + others, covered)
    except (TimeoutError, httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as e:
        logger.warning("No source text for '%s': %s: %s", topic, type(e).__name__, e)
        return ""
