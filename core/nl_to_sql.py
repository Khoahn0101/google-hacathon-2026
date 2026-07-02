import os
import re
from pathlib import Path

from google import genai
from dotenv import load_dotenv

load_dotenv()

PROMPT_PATH = Path(__file__).parent.parent / "prompts" / "sql_system_prompt.txt"
_PROMPT_TEMPLATE = PROMPT_PATH.read_text(encoding="utf-8")

_client = genai.Client(
    vertexai=True,
    project=os.getenv("GOOGLE_CLOUD_PROJECT", ""),
    location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
)
_MODEL = "gemini-2.5-flash"


def generate_sql(user_question: str) -> str:
    prompt = _PROMPT_TEMPLATE.replace("{user_question}", user_question)
    response = _client.models.generate_content(model=_MODEL, contents=prompt)
    return _clean_sql(response.text.strip())


def _clean_sql(raw: str) -> str:
    raw = raw.strip()
    # Strip markdown code fences of any length (``` or ```sql ... ```).
    raw = re.sub(r"^`+(?:sql)?\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\s*`+$", "", raw)
    return raw.strip()
