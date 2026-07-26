"""Structured JSON playbooks: match by complaint type, format action checklists,
and build mailto handoff links. Files live in data/playbooks/*.json so an ops
person can edit them without touching code.
"""
import json
import urllib.parse
from pathlib import Path

PLAYBOOK_PATH = Path(__file__).parent.parent / "data" / "playbooks"

_cache: dict[str, dict] | None = None


def load_playbooks() -> dict[str, dict]:
    global _cache
    if _cache is None:
        _cache = {}
        for path in sorted(PLAYBOOK_PATH.glob("*.json")):
            try:
                pb = json.loads(path.read_text(encoding="utf-8"))
                _cache[pb["id"]] = pb
            except Exception as e:
                print(f"[PLAYBOOK] Failed to load {path.name}: {e}")
    return _cache


def match_playbook(complaint_type: str) -> dict:
    """Return the playbook whose match terms fit the complaint type, else default."""
    playbooks = load_playbooks()
    ctype = (complaint_type or "").lower()
    for pb in playbooks.values():
        if pb["id"] == "default":
            continue
        for term in pb.get("match", []):
            if term.lower() in ctype or ctype in term.lower():
                return pb
    return playbooks.get("default", {})


def format_actions(playbook: dict) -> list[dict]:
    """Checklist items: [{key, action, role, text}]."""
    return [
        {
            "key": f"{playbook.get('id', 'pb')}_{i}",
            "action": step.get("action", ""),
            "role": step.get("role", ""),
            "text": step.get("text", ""),
        }
        for i, step in enumerate(playbook.get("steps", []))
    ]


def _fill(template: str, case: dict) -> str:
    anomaly = case.get("anomaly", {})
    zips = [
        str(z.get("incident_zip"))
        for z in (case.get("drills", {}).get("top_zips") or [])[:3]
    ]
    values = {
        "borough": str(anomaly.get("borough", "N/A")).title(),
        "detected_date": str(anomaly.get("detected_date", "N/A")),
        "observed_count": f"{int(anomaly.get('observed_count', 0)):,}",
        "deviation_pct": str(anomaly.get("deviation_pct", "N/A")),
        "complaint_type": str(anomaly.get("complaint_type", "N/A")),
        "top_zips": ", ".join(zips) if zips else "see dashboard",
    }
    out = template
    for key, val in values.items():
        out = out.replace("{" + key + "}", val)
    return out


def render_email(case: dict, playbook: dict) -> dict:
    """Return {to_role, subject, body} with case values filled in."""
    template = playbook.get("email_template", {})
    return {
        "to_role": template.get("to_role", ""),
        "subject": _fill(template.get("subject", ""), case),
        "body": _fill(template.get("body", ""), case),
    }


def mailto_link(case: dict, playbook: dict) -> str:
    email = render_email(case, playbook)
    return (
        "mailto:?subject=" + urllib.parse.quote(email["subject"])
        + "&body=" + urllib.parse.quote(email["body"])
    )


def format_handoff_card(case: dict, playbook: dict) -> str:
    """Plain-text ops handoff card shown when a case is marked actioned.
    Copy-paste ready for Slack / email / a ticket description."""
    anomaly = case.get("anomaly", {})
    drills = case.get("drills") or {}
    zips = ", ".join(
        str(z.get("incident_zip"))
        for z in (drills.get("top_zips") or [])[:3]
    ) or "see dashboard"
    hours = drills.get("hour_of_day") or []
    peak = (f"{int(max(hours, key=lambda h: h.get('complaint_count', 0)).get('hour', 0)):02d}:00"
            if hours else "n/a")
    agencies = drills.get("agencies") or []
    lead_agency = agencies[0].get("agency_name") if agencies else playbook.get("owner_agency", "n/a")

    steps = "\n".join(
        f"  {i + 1}. [{s.get('action', '').upper()}] ({s.get('role', '')}) {s.get('text', '')}"
        for i, s in enumerate(playbook.get("steps", []))
    )
    completed = len(case.get("completed_steps", []))

    return (
        f"CITYMIND CASE HANDOFF\n"
        f"{'=' * 50}\n"
        f"Case ID:        {case.get('id', 'n/a')}\n"
        f"Status:         actioned -> monitoring\n"
        f"Anomaly:        {anomaly.get('complaint_type', 'n/a')} in "
        f"{str(anomaly.get('borough', 'n/a')).title()} on {anomaly.get('detected_date', 'n/a')}\n"
        f"Deviation:      {anomaly.get('deviation_pct', 'n/a')}% above forecast "
        f"({anomaly.get('observed_count', 0):,} observed vs ~{anomaly.get('expected_count', 0):,} expected)\n"
        f"Top ZIPs:       {zips}\n"
        f"Peak hour:      {peak}\n"
        f"Lead agency:    {lead_agency}\n"
        f"\n"
        f"Playbook:       {playbook.get('title', 'n/a')} (owner: {playbook.get('owner_agency', 'n/a')})\n"
        f"Steps ({completed}/{len(playbook.get('steps', []))} confirmed done):\n"
        f"{steps}\n"
        f"\n"
        f"Outcome check:  automatic — complaint volume for this segment will be\n"
        f"                compared against seasonal and citywide baselines over the\n"
        f"                7 days following the response. Improved -> case closes;\n"
        f"                no improvement -> escalates.\n"
        f"Dashboard:      https://citymind-614773925051.us-central1.run.app\n"
    )
