import os

from google import genai
from dotenv import load_dotenv

load_dotenv()

_client = genai.Client(
    vertexai=True,
    project=os.getenv("GOOGLE_CLOUD_PROJECT", ""),
    location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
)
_MODEL = "gemini-2.5-flash"


def generate_brief(chat_history: list[dict], anomalies: list[dict], kpis: dict) -> str:
    chat_summary = chr(10).join(
        "- Q: " + msg["question"] + chr(10) + "  Insight: " + msg.get("answer_summary", "Data retrieved")
        for msg in chat_history[-5:]
    )

    anomaly_summary = chr(10).join(
        "- [" + a["severity"].upper() + "] " + a["label"] + ": " + a["description"]
        for a in anomalies
    )

    kpi_total = str(kpis.get("total_complaints_30d", "N/A"))
    kpi_open  = str(kpis.get("open_cases", "N/A"))
    kpi_res   = str(kpis.get("avg_resolution_hours", "N/A"))
    kpi_bor   = str(kpis.get("most_active_borough", "N/A"))

    prompt = (
        "You are an expert urban policy analyst for New York City." + chr(10)
        + "Generate a professional Executive Decision Brief for a city department head." + chr(10) + chr(10)
        + "KPIs: Total=" + kpi_total + " | Open=" + kpi_open
        + " | Avg Resolution=" + kpi_res + "h | Top Borough=" + kpi_bor + chr(10) + chr(10)
        + "Session Queries:" + chr(10) + (chat_summary or "No queries this session.") + chr(10) + chr(10)
        + "Active Anomalies:" + chr(10) + (anomaly_summary or "None detected.") + chr(10) + chr(10)
        + "Required sections:" + chr(10)
        + "# CityMind Executive Decision Brief" + chr(10)
        + "## Situation Summary" + chr(10)
        + "## Key Findings" + chr(10)
        + "## Active Alerts" + chr(10)
        + "## Recommended Actions" + chr(10)
        + "## Priority Score (LOW / MEDIUM / HIGH / CRITICAL)" + chr(10)
        + "Be specific and data-driven. Use actual numbers."
    )

    response = _client.models.generate_content(model=_MODEL, contents=prompt)
    return response.text
