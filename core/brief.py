import os

from dotenv import load_dotenv

load_dotenv()

_MODEL = "gemini-2.5-flash"
_client = None


def _get_client():
    """Lazy Vertex client — offline tests import helpers without GCP creds."""
    global _client
    if _client is None:
        from google import genai
        _client = genai.Client(
            vertexai=True,
            project=os.getenv("GOOGLE_CLOUD_PROJECT", ""),
            location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
        )
    return _client


def _case_section(cases: list[dict]) -> str:
    """Render investigation cases (with playbook steps + outcomes) for the prompt."""
    if not cases:
        return ""
    lines = []
    for case in cases:
        anomaly = case.get("anomaly", {})
        lines.append(
            f"- Case {case.get('id')} [{case.get('status', 'open').upper()}]: "
            f"{anomaly.get('complaint_type', 'N/A')} in "
            f"{str(anomaly.get('borough', 'N/A')).title()} "
            f"({anomaly.get('detected_date', 'N/A')}, "
            f"{anomaly.get('deviation_pct', 'N/A')}% above expected)"
        )
        if case.get("playbook_id"):
            lines.append(f"  Playbook: {case['playbook_id']} "
                         f"(completed steps: {len(case.get('completed_steps', []))})")
        outcome = case.get("outcome")
        if outcome:
            lines.append(
                f"  Outcome: {outcome.get('verdict', 'pending')} — "
                f"segment {outcome.get('delta_pct', 'N/A')}% vs seasonal "
                f"{outcome.get('seasonal_delta_pct', 'N/A')}% / citywide "
                f"{outcome.get('citywide_delta_pct', 'N/A')}%"
            )
        if case.get("notes"):
            lines.append(f"  Notes: {case['notes'][:200]}")
    return chr(10).join(lines)


def _playbook_section(cases: list[dict]) -> str:
    """Concrete playbook steps the brief must cite (not invent)."""
    try:
        from .playbook import match_playbook
    except Exception:
        return ""
    lines = []
    for case in cases:
        pb = match_playbook(case.get("anomaly", {}).get("complaint_type", ""))
        if not pb:
            continue
        lines.append(f"Playbook '{pb.get('title')}' (owner: {pb.get('owner_agency')}):")
        for step in pb.get("steps", []):
            lines.append(f"  - [{step.get('action', '').upper()}] "
                         f"({step.get('role', '')}) {step.get('text', '')}")
    return chr(10).join(lines)


def generate_brief(chat_history: list[dict], anomalies: list[dict], kpis: dict,
                   cases: list[dict] | None = None) -> str:
    cases = cases or []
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

    case_summary = _case_section(cases)
    playbook_steps = _playbook_section(cases)

    prompt = (
        "You are an expert urban policy analyst for New York City." + chr(10)
        + "Generate a professional Executive Decision Brief for a city department head." + chr(10) + chr(10)
        + "KPIs: Total=" + kpi_total + " | Open=" + kpi_open
        + " | Avg Resolution=" + kpi_res + "h | Top Borough=" + kpi_bor + chr(10) + chr(10)
        + "Session Queries:" + chr(10) + (chat_summary or "No queries this session.") + chr(10) + chr(10)
        + "Active Anomalies:" + chr(10) + (anomaly_summary or "None detected.") + chr(10) + chr(10)
        + ("Investigation Cases:" + chr(10) + case_summary + chr(10) + chr(10) if case_summary else "")
        + ("Agency Playbook Steps (cite these verbatim in Recommended Actions; "
           "do NOT invent other actions):" + chr(10) + playbook_steps + chr(10) + chr(10)
           if playbook_steps else "")
        + "Required sections:" + chr(10)
        + "# CityMind Executive Decision Brief" + chr(10)
        + "## Situation Summary" + chr(10)
        + "## Key Findings" + chr(10)
        + "## Active Alerts" + chr(10)
        + ("## Investigation Cases" + chr(10) if case_summary else "")
        + "## Recommended Actions" + chr(10)
        + "## Priority Score (LOW / MEDIUM / HIGH / CRITICAL)" + chr(10)
        + "Be specific and data-driven. Use actual numbers."
        + (" In Recommended Actions, reference the playbook steps and their owner "
           "agencies explicitly. If a case outcome shows no_improvement, recommend "
           "escalation per the playbook." if playbook_steps else "")
        + (" When describing outcomes, note the comparison against seasonal and "
           "citywide baselines to avoid overclaiming success." if case_summary else "")
    )

    response = _get_client().models.generate_content(model=_MODEL, contents=prompt)
    return response.text
