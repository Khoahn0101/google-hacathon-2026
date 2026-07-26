"""Case records with an explicit state machine, persisted via the workflow store.

States: open -> investigating -> actioned -> monitoring -> closed
Plus:   escalated (outcome failed), reopened (manual or after escalation)

Idempotency: anomaly -> case is at most 1:1. Cases are keyed by a stable
anomaly_key (borough|complaint_type|detected_date), so Investigate is an
upsert, never a duplicate insert.
"""
from datetime import datetime, timezone

from .firestore_client import get_doc, set_doc, update_doc, list_docs

COLLECTION = "cases"

STATES = ["open", "investigating", "actioned", "monitoring", "closed",
          "escalated", "reopened"]

# Allowed transitions: current state -> set of next states.
TRANSITIONS = {
    "open": {"investigating"},
    "investigating": {"actioned", "closed"},
    "actioned": {"monitoring"},
    "monitoring": {"closed", "escalated"},
    "escalated": {"reopened", "closed"},
    "closed": {"reopened"},
    "reopened": {"investigating"},
}

ACTOR = "dashboard_user"  # single-user phase; becomes real identity after auth


def anomaly_key(anomaly: dict) -> str:
    """Stable 1:1 key for an anomaly."""
    return "|".join([
        str(anomaly.get("borough", "citywide")).lower().replace(" ", "_"),
        str(anomaly.get("complaint_type", "all")).lower().replace(" ", "_"),
        str(anomaly.get("detected_date", "unknown")),
    ])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def upsert_case(anomaly: dict) -> dict:
    """Create the case for this anomaly, or return the existing one (1:1)."""
    key = anomaly_key(anomaly)
    existing = get_doc(COLLECTION, key)
    if existing:
        existing["id"] = key
        return existing

    case = {
        "id": key,
        "anomaly": anomaly,
        "status": "open",
        "status_history": [{"status": "open", "at": _now(), "by": ACTOR}],
        "created_at": _now(),
        "notes": "",
        "playbook_id": None,
        "completed_steps": [],
        "drills": {},
        "outcome": None,
        "interventions": [],
        "intervention_at": None,
    }
    set_doc(COLLECTION, key, case)
    return case


def transition(case_id: str, new_status: str, extra: dict | None = None) -> dict:
    """Move a case to a new state, enforcing the state machine."""
    case = get_doc(COLLECTION, case_id)
    if not case:
        raise ValueError(f"Case not found: {case_id}")
    current = case.get("status", "open")
    if new_status not in TRANSITIONS.get(current, set()):
        raise ValueError(
            f"Illegal transition {current} -> {new_status} for case {case_id}"
        )
    patch = {
        "status": new_status,
        "status_history": case.get("status_history", []) + [
            {"status": new_status, "at": _now(), "by": ACTOR}
        ],
    }
    if new_status == "actioned":
        patch["actioned_at"] = _now()
    if extra:
        patch.update(extra)
    update_doc(COLLECTION, case_id, patch)
    case.update(patch)
    case["id"] = case_id
    return case


def save_case_fields(case_id: str, patch: dict) -> None:
    """Update non-status fields (notes, drills, playbook, outcome...)."""
    update_doc(COLLECTION, case_id, patch)


def get_case(case_id: str) -> dict | None:
    case = get_doc(COLLECTION, case_id)
    if case:
        case["id"] = case_id
    return case


def list_cases(include_closed: bool = True) -> list[dict]:
    cases = list_docs(COLLECTION)
    if not include_closed:
        cases = [c for c in cases if c.get("status") != "closed"]
    return sorted(cases, key=lambda c: c.get("created_at", ""), reverse=True)
