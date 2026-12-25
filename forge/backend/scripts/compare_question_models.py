"""Compare Gemini models on Forge's own quiz prompt.

Every model writes one quiz per topic. A stronger model then answers each
question without seeing the marked answer; where the two disagree, or it finds
the question faulty, a person should look. Costs a few cents of Gemini credit.

    GEMINI_API_KEY=... python scripts/compare_question_models.py > results.json
"""

import asyncio
import json
import os
import random
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.ai import QUIZ_PROMPT, _parse_and_validate

# label → (model, extra generationConfig)
MODELS = {
    "2.5-flash-lite": ("gemini-2.5-flash-lite", {"temperature": 0.4}),
    "3.1-flash-lite": ("gemini-3.1-flash-lite", {}),
    "3.5-flash-lite": ("gemini-3.5-flash-lite", {}),
    "3.5-flash-lite low": ("gemini-3.5-flash-lite", {"thinkingConfig": {"thinkingLevel": "low"}}),
}
CHECKER = ("gemini-3.8-flash", {"thinkingConfig": {"thinkingLevel": "medium"}})
# USD per million tokens (input, output), from ai.google.dev/gemini-api/docs/pricing
PRICES = {
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.8-flash": (0.75, 3.75),
}
TOPICS = [
    "IPL", "90s Bollywood movies", "Naruto", "Minecraft", "Harry Potter", "Mughal Empire",
    "Python programming", "Formula 1", "Human body", "FIFA World Cup 2026", "Taylor Swift", "Indian street food",
]

CHECK_PROMPT = """Answer these multiple-choice trivia questions. For each one give:
- "answer": index (0-3) of the best option, or -1 if no option is correct
- "problem": "" if the question is sound; otherwise a short note, e.g. a false premise, two correct options, or an answer that depends on the date
Return ONLY a JSON array with one {"answer", "problem"} object per question, in order.

"""


async def call(client, model, config, prompt, max_tokens=4096):
    started = time.monotonic()
    response = await client.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
        json={
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": max_tokens, **config},
        },
    )
    if response.status_code != 200:
        raise RuntimeError(f"HTTP {response.status_code}: {response.text[:300]}")
    body = response.json()
    usage = body.get("usageMetadata", {})
    price_in, price_out = PRICES[model]
    tokens_out = usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)
    usd = (usage.get("promptTokenCount", 0) * price_in + tokens_out * price_out) / 1e6
    parts = body["candidates"][0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    return text, time.monotonic() - started, usd


async def one_quiz(client, gate, label, topic):
    model, config = MODELS[label]
    row = {"model": label, "topic": topic}
    async with gate:
        try:
            text, row["seconds"], row["usd"] = await call(client, model, config, QUIZ_PROMPT.format(topic=topic))
            questions = _parse_and_validate(text)
        except Exception as exc:
            return {**row, "error": f"{type(exc).__name__}: {exc}"[:400]}

        # Shuffled, so the checker gets no hint from where the answer was put.
        shuffled = []
        for q in questions:
            order = random.sample(range(4), 4)
            shuffled.append((order, {"question": q.question, "options": [q.options[i] for i in order]}))
        checks = [{}] * len(questions)
        try:
            text, _, row["check_usd"] = await call(
                client, *CHECKER, CHECK_PROMPT + json.dumps([s for _, s in shuffled], ensure_ascii=False), 16000
            )
            checks = json.loads(text)
        except Exception as exc:
            row["check_error"] = f"{type(exc).__name__}: {exc}"[:400]

    row["questions"] = []
    for q, (order, _), check in zip(questions, shuffled, checks):
        answer = check.get("answer")
        original = order[answer] if isinstance(answer, int) and 0 <= answer < 4 else answer
        row["questions"].append({**q.model_dump(), "checker": original, "problem": check.get("problem", "")})
    return row


async def main():
    gate = asyncio.Semaphore(12)
    async with httpx.AsyncClient(timeout=90) as client:
        rows = await asyncio.gather(*(one_quiz(client, gate, m, t) for t in TOPICS for m in MODELS))
    json.dump(rows, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    asyncio.run(main())
