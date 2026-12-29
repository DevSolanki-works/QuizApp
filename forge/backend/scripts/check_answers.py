"""
Compare cheap ways for the AI to check its own quiz questions.

SPENDS ANTHROPIC CREDIT: about Rs 0.15 a quiz. LIMIT stops the run.
It prints every question with what each check says, to be judged by a person.

    ANTHROPIC_API_KEY=... python scripts/check_answers.py
"""

import asyncio
import random
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # allow `app.*` imports

import anthropic

from app.core.config import settings
from app.models.quiz import Question
from app.services import ai, bank

RUPEES = 92.88  # per dollar
PRICE_IN, PRICE_OUT = 0.10, 0.50  # dollars per million tokens
LIMIT = 1.0
WORST_CASE = 0.3  # one quiz with every retry and check

# Topic, level, and how many quizzes in a row.
TOPICS = [("Friends TV show", "medium", 3), ("Kakegurui", "medium", 1), ("Mahabharat", "hard", 1),
          ("Naruto", "hard", 1), ("Cricket World Cup", "hard", 1)]

ASK = ("You check multiple-choice trivia for a quiz game. For each question work out the answer yourself. "
       "Some questions are faulty: built on something that isn't true, with no right option, or with two. "
       "Give those 0. If you don't know, give ?. ")
CHECKS = {
    "short": (ASK + "Reply with one line per question and nothing else: its number, a colon, "
              "then the letter of the right option, 0 or ?. Example: 3: B", {"type": "disabled"}),
    "reason": (ASK + "Reply with one line per question: its number, a colon, what you know about it in at most "
               "20 words, then an arrow and the letter of the right option, 0 or ?. "
               "Example: 3: Paris hosted the 1900 Games → B", {"type": "disabled"}),
    "think": (ASK + "Reply with one line per question and nothing else: its number, a colon, "
              "then the letter of the right option, 0 or ?. Example: 3: B", {"type": "adaptive"}),
}
RUNS = {"short": 3, "reason": 2, "think": 1}

spent = 0.0


def tokens(text: str) -> float:
    return sum(1 / 3 if c.isascii() else 1.2 for c in text)


def count_writing() -> None:
    """Price the writer with a deliberately high guess: its replies are cut off before their usage arrives."""
    real_request, real_parse = ai.quiz_request, ai.parse_line

    def request(*args, **kwargs):
        global spent
        body = real_request(*args, **kwargs)
        spent += tokens(body["system"] + body["messages"][0]["content"]) * PRICE_IN / 1e6 * RUPEES
        spent += 150 * PRICE_OUT / 1e6 * RUPEES
        return body

    def parse(line):
        global spent
        spent += tokens(line) * PRICE_OUT / 1e6 * RUPEES
        return real_parse(line)

    ai.quiz_request, ai.parse_line = request, parse


async def check(client, name: str, topic: str, questions: list[Question]):
    """Return each question's verdict ("ok", "0", "?" or the other option), the seconds and the price."""
    global spent
    system, thinking = CHECKS[name]
    orders, text = [], f"TOPIC: {topic}\n"
    for i, q in enumerate(questions, 1):
        order = random.sample(q.options, 4)
        orders.append(order)
        text += f"\n{i}. {q.question}\n" + "\n".join(f"{'ABCD'[j]}) {o}" for j, o in enumerate(order)) + "\n"
    started = time.monotonic()
    reply = await client.messages.create(
        model=settings.ANTHROPIC_MODEL, max_tokens=3000, thinking=thinking,
        output_config={"effort": "low"}, system=system, messages=[{"role": "user", "content": text}],
    )
    price = (reply.usage.input_tokens * PRICE_IN + reply.usage.output_tokens * PRICE_OUT) / 1e6 * RUPEES
    spent += price
    said = "".join(b.text for b in reply.content if b.type == "text")
    verdicts = ["-"] * len(questions)
    for line in said.splitlines():
        if m := re.match(r"\s*(\d+)[:.](?:.*→)?\s*([ABCD0?])\W*$", line):
            i = int(m[1]) - 1
            if 0 <= i < len(questions):
                q, pick = questions[i], m[2]
                if pick in "ABCD":
                    pick = orders[i]["ABCD".index(pick)]
                    pick = "ok" if pick == q.options[q.correct_index] else pick
                verdicts[i] = pick
    return verdicts, time.monotonic() - started, price


async def main() -> None:
    count_writing()
    async with anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY, max_retries=1) as client:
        for topic, level, quizzes in TOPICS:
            had = bank.Covered(topic, [])
            for number in range(1, quizzes + 1):
                if spent + WORST_CASE > LIMIT:
                    print("Stopped: spending limit")
                    return
                before = spent
                try:
                    qs = [p async for p in ai.write_questions(topic, had.lines, level) if isinstance(p, Question)]
                except Exception as e:
                    print(f"\n## {topic} {number}: {type(e).__name__}: {e}")
                    continue
                wrote = spent - before
                jobs = [name for name, runs in RUNS.items() for _ in range(runs)]
                results = await asyncio.gather(*(check(client, n, topic, qs) for n in jobs))
                print(f"\n## {topic} ({level}), quiz {number}, writing Rs {wrote:.3f}; "
                      + "; ".join(f"{n} {r[1]:.1f} s Rs {r[2]:.4f}" for n, r in zip(jobs, results)))
                for i, q in enumerate(qs):
                    answer = q.options[q.correct_index]
                    had.add(q.question, answer)
                    others = " / ".join(o for o in q.options if o != answer)
                    print(f"{i + 1}. {q.question} → {answer}  [{others}]")
                    print("     " + " | ".join(f"{n}: {r[0][i]}" for n, r in zip(jobs, results)))
    print(f"\nSpent at most about Rs {spent:.2f}")


if __name__ == "__main__":
    asyncio.run(main())
