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

logger = logging.getLogger(__name__)

API = "https://en.wikipedia.org/w/api.php"
SECONDS = 2.5  # players are waiting
PAGES = 3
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


def choose(pages: list[tuple[str, str]]) -> str:
    """
    Pick paragraphs up to TEXT_LENGTH, from (title, extract) pairs, best page first.

    The first page's opening is always in. The rest is drawn at random, so that a
    second quiz on the same topic is written from other parts.
    """
    drawn, used = [], 0
    pool = [(p, i, text) for p, (_, extract) in enumerate(pages) for i, text in enumerate(paragraphs(extract))]
    opening, rest = pool[:1], pool[1:]
    random.shuffle(rest)
    for item in opening + rest:
        if used + len(item[2]) <= TEXT_LENGTH:
            drawn.append(item)
            used += len(item[2])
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


async def find(topic: str) -> str:
    """Return text about the topic, or "" when there is none in time."""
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
            return choose(await asyncio.gather(*(_extract(client, t) for t in titles)))
    except (TimeoutError, httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as e:
        logger.warning("No source text for '%s': %s: %s", topic, type(e).__name__, e)
        return ""
