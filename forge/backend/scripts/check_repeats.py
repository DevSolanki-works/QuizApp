"""
Play topics several times in a row as one player and show what the AI repeats.

SPENDS ANTHROPIC CREDIT: about Rs 0.08 a quiz. LIMIT stops the run. No database is
used: every quiz is told what the earlier ones had, as if the bank held only those.

    ANTHROPIC_API_KEY=... python scripts/check_repeats.py
"""

import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # allow `app.*` imports

from app.models.quiz import Question
from app.services import ai, bank

RUPEES = 92.88  # per dollar
PRICE_IN, PRICE_OUT = 0.10, 0.50  # dollars per million tokens
LIMIT = 1.2
WORST_CASE = 0.25  # one quiz with every retry

# Topic, and how many quizzes in a row.
TOPICS = [("Mahabharat", 4), ("Friends TV show", 3), ("Kakegurui", 2), ("adobe illustrator", 2), ("महाभारत", 2)]

spent = 0.0
requests = 0


def tokens(text: str) -> float:
    """A deliberately high guess: English has about 4 letters a token, Hindi far fewer."""
    return sum(1 / 3 if c.isascii() else 1.2 for c in text)


def count_spending() -> None:
    """Price every request and every line that arrives; replies are cut off before their usage does."""
    real_request, real_parse = ai.quiz_request, ai.parse_line

    def request(*args, **kwargs):
        global spent, requests
        body = real_request(*args, **kwargs)
        requests += 1
        spent += tokens(body["system"] + body["messages"][0]["content"]) * PRICE_IN / 1e6 * RUPEES
        spent += 150 * PRICE_OUT / 1e6 * RUPEES  # written but not read when we stop it
        return body

    def parse(line):
        global spent
        spent += tokens(line) * PRICE_OUT / 1e6 * RUPEES
        return real_parse(line)

    ai.quiz_request, ai.parse_line = request, parse


async def main() -> None:
    count_spending()
    for topic, quizzes in TOPICS:
        had = bank.Covered(topic, [])
        for number in range(1, quizzes + 1):
            if spent + WORST_CASE > LIMIT:
                print("Stopped: spending limit")
                return
            started, before, first, lines, repeats = time.monotonic(), requests, None, [], 0
            error = ""
            try:
                async for part in ai.write_questions(topic, had.lines):
                    if isinstance(part, Question):
                        first = first or time.monotonic() - started
                        answer = part.options[part.correct_index]
                        repeat = had.has(part.question, answer)
                        repeats += repeat
                        lines.append(("REPEAT " if repeat else "") + bank.Covered.line(part.question, answer))
            except Exception as e:
                error = f"{type(e).__name__}: {e}"
            print(f"\n## {topic}, quiz {number}: {len(lines)} questions, {repeats} known repeats, "
                  f"{requests - before} requests, first {first or 0:.1f} s, all {time.monotonic() - started:.1f} s {error}")
            for line in lines:
                print("  " + line)
                question, answer = line.removeprefix("REPEAT ").split(" → ", 1)
                had.add(question, answer)
    print(f"\nSpent at most about Rs {spent:.2f}")


if __name__ == "__main__":
    asyncio.run(main())
