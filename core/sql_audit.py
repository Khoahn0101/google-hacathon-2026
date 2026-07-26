"""Persist NL→SQL audit rows for trust / judge transparency."""
from __future__ import annotations

from datetime import datetime, timezone

from .firestore_client import set_doc, list_docs

COLLECTION = "sql_audit"
MAX_RECENT = 50


def log_sql_audit(
    *,
    question: str = "",
    sql: str = "",
    row_count: int = 0,
    bytes_billed: int | None = None,
    ok: bool = True,
    error: str = "",
    source: str = "query",
) -> dict:
    """Write one audit record. Doc id is timestamp-based for ordering."""
    at = datetime.now(timezone.utc).isoformat()
    record = {
        "question": (question or "")[:500],
        "sql": (sql or "")[:4000],
        "row_count": int(row_count or 0),
        "bytes_billed": bytes_billed,
        "ok": bool(ok),
        "error": (error or "")[:1000],
        "source": source,
        "at": at,
    }
    doc_id = at.replace(":", "-")
    set_doc(COLLECTION, doc_id, record)
    record["id"] = doc_id
    return record


def list_recent_audits(limit: int = 10) -> list[dict]:
    rows = list_docs(COLLECTION)
    rows = sorted(rows, key=lambda r: r.get("at", ""), reverse=True)
    return rows[:limit]
