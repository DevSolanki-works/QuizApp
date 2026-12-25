"""TEMPORARY: write 30 quizzes for a blind check of Claude Haiku 5.5. Spends credit.

Prints the 300 questions shuffled and unlabelled (QUESTIONS), then which model
wrote each (KEY) and the measured cost (SUMMARY). Stops before Rs 10.
"""

import asyncio
import base64
import gzip
import json
import random
import sys
import time
from pathlib import Path

import anthropic
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import ai

TOPICS = [
    "IPL", "90s Bollywood movies", "Naruto", "Minecraft", "Harry Potter",
    "Mughal Empire", "Formula 1", "Human body", "Marvel movies", "Indian street food",
]
RUPEES = 92.88
LIMIT = 10.0
# Room kept for the request about to be sent, so the total stays under LIMIT.
WORST_CASE = 1.5
HAIKU, GEMINI = (0.10, 0.50), (0.30, 2.50)  # dollars per million tokens, in and out


async def ask_haiku(client, effort, topic):
    reply = await client.messages.create(
        model="claude-haiku-5-5",
        max_tokens=16000,
        output_config={"effort": effort},
        system=ai.QUIZ_INSTRUCTIONS,
        messages=[{"role": "user", "content": f"TOPIC: {topic}"}],
    )
    usage = (reply.usage.input_tokens, reply.usage.output_tokens)
    text = "".join(b.text for b in reply.content if b.type == "text")
    return text, usage, reply.stop_reason


async def ask_flash_lite(client, _, topic):
    text, u = await ai.ask_gemini(client, "gemini-3.5-flash-lite", ai.QUIZ_INSTRUCTIONS, f"TOPIC: {topic}")
    return text, (u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)), "ok"


def pack(value):
    return base64.b64encode(gzip.compress(json.dumps(value, ensure_ascii=False).encode())).decode()


async def main():
    questions, summary, spent = [], [], 0.0
    # No retries: a retried request could be charged twice without being counted.
    claude = anthropic.AsyncAnthropic(max_retries=0, timeout=120)
    async with claude, httpx.AsyncClient(timeout=60) as gemini:
        arms = [
            ("haiku-low", ask_haiku, claude, "low", HAIKU),
            ("haiku-high", ask_haiku, claude, "high", HAIKU),
            ("gemini-3.5-flash-lite", ask_flash_lite, gemini, None, GEMINI),
        ]
        for name, ask, client, effort, (price_in, price_out) in arms:
            for topic in TOPICS:
                row = {"model": name, "topic": topic}
                summary.append(row)
                if spent + WORST_CASE > LIMIT:
                    row["error"] = "skipped: spending limit"
                    continue
                started = time.monotonic()
                try:
                    text, (used_in, used_out), stop = await ask(client, effort, topic)
                    rupees = (used_in * price_in + used_out * price_out) / 1e6 * RUPEES
                    spent += rupees
                    row.update(seconds=round(time.monotonic() - started, 1), tokens_in=used_in,
                               tokens_out=used_out, rupees=round(rupees, 4), stop=stop)
                    clean = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```")
                    row["fenced"] = clean != text.strip()
                    for q in ai.parse_quiz(clean):
                        questions.append({"model": name, "topic": topic, "q": q.question,
                                          "options": q.options, "marked": q.options[q.correct_index]})
                except Exception as exc:
                    row["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
                    if isinstance(exc, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
                        sys.exit("Anthropic refused the key; nothing was spent")
    random.shuffle(questions)
    key = [q.pop("model") for q in questions]
    print("QUESTIONS", pack(questions))
    print("KEY", pack(key))
    print("SUMMARY", pack({"rupees": round(spent, 3), "rows": summary}))


asyncio.run(main())
