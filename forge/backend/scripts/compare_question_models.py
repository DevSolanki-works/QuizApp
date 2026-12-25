"""Compare models at writing Forge quizzes, before switching model or prompt.

Each model writes one quiz per topic with the live prompt. A stronger model then
answers every question without seeing the marked answer and notes problems. Read
the flagged questions yourself: the checker makes mistakes too, and misses some.

    cd forge/backend
    GEMINI_API_KEY=... python scripts/compare_question_models.py gemini-3.5-flash-lite gemini-3.8-flash

Costs roughly $0.01 of Gemini credit per model and topic, mostly for checking.
This spends real money: ask the owner before every run.

December 2026, questions with a clear problem according to the checker:
    gemini-2.5-flash-lite, old prompt    25 of 100
    gemini-2.5-flash-lite, this prompt    6 of 90    (3 seconds, $0.0005 a quiz)
    gemini-3.5-flash-lite, this prompt    2 of 200   (3 seconds, $0.0026 a quiz)
    gemini-3.8-flash, this prompt         0 of 100   (8 seconds, $0.0040 a quiz)
"""

import asyncio
import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import ai

CHECKER = "gemini-3.8-flash"
TOPICS = [
    "IPL", "90s Bollywood movies", "Naruto", "Minecraft", "Harry Potter",
    "Mughal Empire", "Formula 1", "Human body", "Marvel movies", "Indian street food",
]
CHECK_INSTRUCTIONS = """You fact-check multiple-choice trivia. For each question give:
- "answer": index (0-3) of the best option, or -1 if no option is correct
- "problem": "" if the question is sound; otherwise a short note: a false premise, two correct options, or outdated
Return ONLY a JSON array with one {"answer", "problem"} object per question, in order."""


async def one_quiz(client, gate, model, topic):
    async with gate:
        started = time.monotonic()
        try:
            text, _ = await ai.ask_gemini(client, model, ai.QUIZ_INSTRUCTIONS, f"TOPIC: {topic}")
            questions = ai.parse_quiz(text)
        except Exception as exc:
            return [f"{topic}: no quiz ({type(exc).__name__}: {exc})"], 0, 0.0
        seconds = time.monotonic() - started
        listing = json.dumps([{"question": q.question, "options": q.options} for q in questions], ensure_ascii=False)
        try:
            text, _ = await ai.ask_gemini(client, CHECKER, CHECK_INSTRUCTIONS, listing, thinking="medium")
            checks = json.loads(text)
        except Exception as exc:
            return [f"{topic}: not checked ({type(exc).__name__}: {exc})"], 0, seconds
    flagged = [
        f"{topic}: {q.question} {q.options} marked: {q.options[q.correct_index]!r}. {c.get('problem')}"
        for q, c in zip(questions, checks)
        if c.get("problem") or c.get("answer") != q.correct_index
    ]
    return flagged, len(questions), seconds


async def main():
    models = sys.argv[1:]
    if not models or not ai.settings.GEMINI_API_KEY:
        sys.exit(__doc__)
    gate = asyncio.Semaphore(12)
    async with httpx.AsyncClient(timeout=120) as client:
        for model in models:
            results = await asyncio.gather(*(one_quiz(client, gate, model, t) for t in TOPICS))
            flagged = [line for lines, _, _ in results for line in lines]
            checked = sum(count for _, count, _ in results)
            print(f"\n== {model}: {len(flagged)} flagged, {checked} checked, slowest {max(r[2] for r in results):.1f}s")
            print("\n".join(flagged))


if __name__ == "__main__":
    asyncio.run(main())
