"""AI email agent: drafts a context-aware handoff email for a case with Gemini.

Sending is delegated to core.handoff (DemoOutboxProvider by default).
"""
import os
import re
import json

from dotenv import load_dotenv

load_dotenv()

USE_FALLBACK = os.getenv("USE_FALLBACK", "false").lower() == "true"

# Demo directory: playbook owner agency -> pretend inbox. Clearly fake domains
# so nobody mistakes the demo for a real dispatch system.
AGENCY_DIRECTORY = {
    "DSNY": "district.supervisor@dsny.demo.nyc",
    "NYPD": "precinct.liaison@nypd.demo.nyc",
    "HPD": "inspections.lead@hpd.demo.nyc",
    "DEP": "leak.response@dep.demo.nyc",
    "DOT": "street.ops@dot.demo.nyc",
    "OTI / 311 Operations": "agency.liaison@oti.demo.nyc",
}
DEFAULT_RECIPIENT = "operations@citymind.demo.nyc"

_MODEL = "gemini-2.5-flash"
_client = None


def _get_client():
    global _client
    if _client is None:
        from google import genai
        _client = genai.Client(
            vertexai=True,
            project=os.getenv("GOOGLE_CLOUD_PROJECT", ""),
            location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
        )
    return _client


def recipient_for(playbook: dict, *, escalated: bool = False) -> str:
    if escalated:
        esc = playbook.get("escalation") or {}
        agency = esc.get("next_owner") or playbook.get("owner_agency", "")
    else:
        agency = playbook.get("owner_agency", "")
    return AGENCY_DIRECTORY.get(agency, DEFAULT_RECIPIENT)


def _drill_summary(case: dict) -> str:
    drills = case.get("drills") or {}
    parts = []
    zips = drills.get("top_zips") or []
    if zips:
        parts.append("Top ZIPs: " + ", ".join(
            f"{z.get('incident_zip')} ({int(z.get('complaint_count', 0)):,})"
            for z in zips[:3]))
    hours = drills.get("hour_of_day") or []
    if hours:
        peak = max(hours, key=lambda h: h.get("complaint_count", 0))
        parts.append(f"Peak hour: {int(peak.get('hour', 0)):02d}:00")
    agencies = drills.get("agencies") or []
    if agencies:
        parts.append(f"Lead responding agency: {agencies[0].get('agency_name')}")
    addrs = drills.get("repeat_addresses") or []
    if addrs:
        parts.append(
            f"Top repeat address: {addrs[0].get('incident_address')} "
            f"({int(addrs[0].get('complaint_count', 0)):,})"
        )
    return "\n".join(parts)


def _steps_for_draft(playbook: dict, case: dict) -> list[dict]:
    if case.get("status") == "escalated" and playbook.get("escalation"):
        return playbook["escalation"].get("steps") or playbook.get("steps", [])
    return playbook.get("steps", [])


def draft_email(case: dict, playbook: dict) -> dict:
    """Return {to, to_role, subject, body}. Gemini-drafted; template fallback."""
    escalated = case.get("status") == "escalated"
    template = _template_email(case, playbook, escalated=escalated)
    if USE_FALLBACK:
        return template

    anomaly = case.get("anomaly", {})
    steps_src = _steps_for_draft(playbook, case)
    steps = "\n".join(
        f"- [{s.get('action', '').upper()}] ({s.get('role', '')}) {s.get('text', '')}"
        for s in steps_src
    )
    esc_note = ""
    if escalated:
        esc = playbook.get("escalation") or {}
        esc_note = (
            f"\nThis is an ESCALATION to {esc.get('next_owner', 'next owner')}. "
            "Prior action did not beat outcome baselines.\n"
        )
    prompt = (
        "You are an operations coordinator at NYC's 311 intelligence desk. "
        "Write a concise, professional handoff email to the responsible agency "
        "contact about a complaint-volume anomaly. Ground every number in the "
        "data below — do not invent figures.\n\n"
        f"{esc_note}"
        f"Anomaly: {anomaly.get('complaint_type')} in "
        f"{str(anomaly.get('borough', '')).title()} on {anomaly.get('detected_date')}. "
        f"{anomaly.get('observed_count', 0):,} complaints observed vs "
        f"~{anomaly.get('expected_count', 0):,} expected "
        f"({anomaly.get('deviation_pct')}% deviation).\n"
        f"Investigation findings:\n{_drill_summary(case) or 'None yet.'}\n\n"
        f"Agency playbook ({playbook.get('title')}, owner {playbook.get('owner_agency')}):\n"
        f"{steps}\n"
        f"SLA context: {playbook.get('sla_hint', '')}\n"
        f"Analyst notes: {case.get('notes') or 'None.'}\n\n"
        "Requirements: under 180 words. Numbered action requests drawn from the "
        "playbook steps (do not invent new actions). Ask for a status update "
        "deadline. Sign as 'CityMind Operations Desk'.\n"
        'Return ONLY JSON: {"subject": "...", "body": "..."}'
    )
    try:
        response = _get_client().models.generate_content(model=_MODEL, contents=prompt)
        text = response.text.strip()
        match = re.search(r"\{.*\}", text, re.DOTALL)
        data = json.loads(match.group(0) if match else text)
        subject = str(data.get("subject", "")).strip()
        body = str(data.get("body", "")).strip()
        if not subject or not body:
            raise ValueError("empty draft")
        to_role = (
            (playbook.get("escalation") or {}).get("to_role")
            if escalated
            else playbook.get("email_template", {}).get("to_role", "agency contact")
        )
        return {
            "to": recipient_for(playbook, escalated=escalated),
            "to_role": to_role or "agency contact",
            "subject": subject,
            "body": body,
            "drafted_by": "gemini",
        }
    except Exception as e:
        print(f"[EMAIL AGENT] draft failed, using template: {e}")
        return template


def _template_email(case: dict, playbook: dict, *, escalated: bool = False) -> dict:
    from .playbook import render_email
    email = render_email(case, playbook)
    subject = email.get("subject", "")
    body = email.get("body", "")
    if escalated:
        esc = playbook.get("escalation") or {}
        subject = f"[ESCALATION] {subject}"
        body = (
            f"ESCALATION — prior response did not beat baselines.\n"
            f"Next owner: {esc.get('next_owner', 'N/A')}\n\n"
            + body
        )
        to_role = esc.get("to_role", email.get("to_role", "agency contact"))
    else:
        to_role = email.get("to_role", "agency contact")
    return {
        "to": recipient_for(playbook, escalated=escalated),
        "to_role": to_role,
        "subject": subject,
        "body": body,
        "drafted_by": "template",
    }


def send_email(case_id: str, email: dict) -> dict:
    """Backward-compatible wrapper — delegates to the handoff provider."""
    from .handoff import get_provider
    return get_provider().send(case_id, email)


def list_outbox(case_id: str | None = None) -> list[dict]:
    from .handoff import get_provider
    return get_provider().list_sent(case_id)
