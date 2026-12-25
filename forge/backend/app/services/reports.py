"""Questions players flagged as wrong, saved to Supabase (question_reports).

Rows hold the question and where it came from, never who reported it.
Read them grouped in the Supabase view reported_questions.
"""

from __future__ import annotations

import httpx

from app.core.config import settings
from app.models.quiz import Question


async def save_report(question: Question, topic: str, chosen_index: int | None) -> None:
    """Store one report. Raises httpx.HTTPError if it could not be saved."""
    key = settings.supabase_server_key
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            f"{settings.SUPABASE_URL}/rest/v1/question_reports",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            json={
                "topic": topic,
                "question": question.question,
                "options": question.options,
                "correct_index": question.correct_index,
                "chosen_index": chosen_index,
                "source": question.source,
            },
        )
        response.raise_for_status()
