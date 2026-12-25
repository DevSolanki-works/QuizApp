"""
Check that the AI gives different wordings of a topic one name, and different topics different names.

SPENDS ANTHROPIC CREDIT: about Rs 0.012 a wording. LIMIT stops the run.

    ANTHROPIC_API_KEY=... python scripts/check_topic_names.py
"""

import asyncio
import sys
from pathlib import Path

import anthropic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # allow `app.*` imports

from app.services import ai

RUPEES = 92.88  # per dollar
PRICE_IN, PRICE_OUT = 0.10, 0.50  # dollars per million tokens
LIMIT = 0.7
WORST_CASE = 0.02

# Each line is one topic, typed in different ways. Every line should get its own name.
TOPICS = [
    ["ipl", "IPL cricket", "indian premier league"],
    ["IPL 2016 final"],
    ["Harry Potter", "harry poter", "Harry Potter books and movies"],
    ["Harry Potter spells"],
    ["90s bollywood", "Bollywood movies of the 1990s", "bollywood 90's films"],
    ["Bollywood"],
    ["ww2", "World War II", "second world war"],
    ["ww1"],
    ["F1", "formula one", "Formula 1 racing"],
    ["Virat Kohli", "kohli", "virat kohli cricketer"],
    ["Chemistry class 10", "class 10 chemistry", "10th chemistry"],
    ["Python programming", "python coding", "python language"],
    ["pythons snakes"],
    ["Marvel movies", "MCU", "marvel cinematic universe"],
    ["Marvel comics"],
    ["kpop", "K-pop"],
    ["BTS"],
    ["हैरी पॉटर"],
]


async def main() -> None:
    spent = 0.0
    names = {}
    gate = asyncio.Semaphore(5)

    async def name(client, wording):
        nonlocal spent
        async with gate:
            if spent + 5 * WORST_CASE > LIMIT:
                names[wording] = "skipped: spending limit"
                return
            spent += WORST_CASE
            try:
                reply = await client.messages.create(**ai.quiz_request(wording), stop_sequences=["}"])
            except anthropic.BadRequestError as e:  # refused, so not charged
                spent -= WORST_CASE
                names[wording] = str(e)[:150]
                return
            except Exception as e:
                names[wording] = f"{type(e).__name__}: {str(e)[:150]}"
                return
            usage = reply.usage
            spent += (usage.input_tokens * PRICE_IN + usage.output_tokens * PRICE_OUT) / 1e6 * RUPEES - WORST_CASE
            line = "".join(b.text for b in reply.content if b.type == "text") + "}"
            part = ai.parse_line(line)
            names[wording] = part.key if isinstance(part, ai.TopicName) else f"no name: {line[:100]!r}"

    # No retries: a repeated request could be charged twice without being counted.
    async with anthropic.AsyncAnthropic(max_retries=0, timeout=30) as client:
        await asyncio.gather(*(name(client, w) for topic in TOPICS for w in topic))

    owner = {}
    for topic in TOPICS:
        for wording in topic:
            clash = owner.setdefault(names[wording], topic) is not topic
            split = names[wording] != names[topic[0]]
            print(f"{'CLASH ' if clash else ''}{'SPLIT ' if split else ''}{wording}  ->  {names[wording]}")
    print(f"Spent about Rs {spent:.2f}")


if __name__ == "__main__":
    asyncio.run(main())
