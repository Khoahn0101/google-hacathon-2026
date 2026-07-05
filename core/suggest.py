import os
import json
import re

from google import genai
from dotenv import load_dotenv

load_dotenv()

USE_FALLBACK = os.getenv("USE_FALLBACK", "false").lower() == "true"

_client = genai.Client(
    vertexai=True,
    project=os.getenv("GOOGLE_CLOUD_PROJECT", ""),
    location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
)
_MODEL = "gemini-2.5-flash"

STATIC_SUGGESTIONS = [
    "Show daily noise complaint trends over the last 30 days",
    "Map noise complaints across the city",
    "What are the top 8 complaint types citywide?",
]


def suggest_followups(question: str, answer: str) -> list[str]:
    """Return 3 short follow-up questions for the current exchange."""
    if USE_FALLBACK:
        return STATIC_SUGGESTIONS

    prompt = (
        "You suggest follow-up questions for a NYC 311 data dashboard.\n"
        "The data covers complaint records with borough, complaint_type, dates, "
        "location coordinates, and status.\n\n"
        f"The user just asked: {question}\n"
        f"Answer summary: {answer[:400]}\n\n"
        "Suggest exactly 3 natural next questions the user might ask. Each under "
        "10 words. At least one should drill down (specific borough or complaint "
        "type) and one should change the view (trend over time or map of locations).\n"
        'Return ONLY a JSON array of 3 strings, e.g. ["...", "...", "..."]'
    )
    try:
        response = _client.models.generate_content(model=_MODEL, contents=prompt)
        text = response.text.strip()
        match = re.search(r"\[.*\]", text, re.DOTALL)
        suggestions = json.loads(match.group(0) if match else text)
        return [str(s) for s in suggestions][:3]
    except Exception as e:
        print(f"[SUGGEST ERROR] {e}")
        return STATIC_SUGGESTIONS
