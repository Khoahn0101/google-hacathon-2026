"""Handoff delivery providers.

DemoOutboxProvider persists to Firestore/local JSON — no real email.
Swap get_provider() later for SendGrid / ServiceNow / Open311 without
changing the email drafting path in email_agent.py.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol

from .firestore_client import set_doc, list_docs

OUTBOX_COLLECTION = "outbox"
DEFAULT_RECIPIENT = "operations@citymind.demo.nyc"


class HandoffProvider(Protocol):
    def send(self, case_id: str, payload: dict) -> dict: ...
    def list_sent(self, case_id: str | None = None) -> list[dict]: ...


class DemoOutboxProvider:
    """Demo-only handoff: write to the outbox collection. No real delivery."""

    def send(self, case_id: str, payload: dict) -> dict:
        sent_at = datetime.now(timezone.utc).isoformat()
        record = {
            "case_id": case_id,
            "to": payload.get("to", DEFAULT_RECIPIENT),
            "to_role": payload.get("to_role", ""),
            "subject": payload.get("subject", ""),
            "body": payload.get("body", ""),
            "drafted_by": payload.get("drafted_by", "template"),
            "status": "sent (demo)",
            "sent_at": sent_at,
            "provider": "demo_outbox",
        }
        doc_id = f"{case_id}|{sent_at}".replace(":", "-")
        set_doc(OUTBOX_COLLECTION, doc_id, record)
        return record

    def list_sent(self, case_id: str | None = None) -> list[dict]:
        emails = list_docs(OUTBOX_COLLECTION)
        if case_id:
            emails = [e for e in emails if e.get("case_id") == case_id]
        return sorted(emails, key=lambda e: e.get("sent_at", ""), reverse=True)


_provider: HandoffProvider | None = None


def get_provider() -> HandoffProvider:
    """Return the active handoff provider (demo outbox by default)."""
    global _provider
    if _provider is None:
        _provider = DemoOutboxProvider()
    return _provider


def set_provider(provider: HandoffProvider) -> None:
    """Test / future swap-in hook (e.g. SendGridProvider)."""
    global _provider
    _provider = provider
