"""Workflow-state store: Firestore in production, local JSON in fallback/offline mode.

Collections:
  cases/{anomaly_key}          mutable case record + status history
  watchlist_rules/{rule_id}    user-defined monitored metrics
  metric_results/{result_id}   latest evaluation output per rule/case

BigQuery stays the analytics engine; this store only holds low-volume,
frequently-updated workflow records (wrong fit for BQ row updates).
"""
import os
import json
import threading
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

USE_FALLBACK = os.getenv("USE_FALLBACK", "false").lower() == "true"
GCP_PROJECT = os.getenv("GOOGLE_CLOUD_PROJECT", "")
LOCAL_STATE_PATH = Path(__file__).parent.parent / "data" / "local_state"

_lock = threading.Lock()
_firestore_client = None
_firestore_failed = False


def _get_firestore():
    """Return a Firestore client, or None if unavailable (then JSON store is used)."""
    global _firestore_client, _firestore_failed
    if USE_FALLBACK or not GCP_PROJECT or _firestore_failed:
        return None
    if _firestore_client is not None:
        return _firestore_client
    try:
        from google.cloud import firestore

        _firestore_client = firestore.Client(project=GCP_PROJECT)
        # Cheap connectivity probe so we fail over once, not on every call.
        next(iter(_firestore_client.collections()), None)
        return _firestore_client
    except Exception as e:
        print(f"[STORE] Firestore unavailable, using local JSON store: {e}")
        _firestore_failed = True
        _firestore_client = None
        return None


# ── Local JSON store (fallback + offline demo) ────────────────────────────────

def _local_file(collection: str) -> Path:
    LOCAL_STATE_PATH.mkdir(parents=True, exist_ok=True)
    return LOCAL_STATE_PATH / f"{collection}.json"


def _local_read(collection: str) -> dict:
    path = _local_file(collection)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _local_write(collection: str, data: dict) -> None:
    _local_file(collection).write_text(
        json.dumps(data, indent=2, default=str), encoding="utf-8"
    )


# ── Public API ────────────────────────────────────────────────────────────────

def get_doc(collection: str, doc_id: str) -> dict | None:
    client = _get_firestore()
    if client:
        snap = client.collection(collection).document(doc_id).get()
        return snap.to_dict() if snap.exists else None
    with _lock:
        return _local_read(collection).get(doc_id)


def set_doc(collection: str, doc_id: str, data: dict) -> None:
    """Full overwrite (upsert)."""
    client = _get_firestore()
    if client:
        client.collection(collection).document(doc_id).set(data)
        return
    with _lock:
        store = _local_read(collection)
        store[doc_id] = data
        _local_write(collection, store)


def update_doc(collection: str, doc_id: str, patch: dict) -> None:
    client = _get_firestore()
    if client:
        client.collection(collection).document(doc_id).set(patch, merge=True)
        return
    with _lock:
        store = _local_read(collection)
        store.setdefault(doc_id, {}).update(patch)
        _local_write(collection, store)


def list_docs(collection: str) -> list[dict]:
    """Return all docs in a collection, each including its 'id'."""
    client = _get_firestore()
    if client:
        out = []
        for snap in client.collection(collection).stream():
            d = snap.to_dict() or {}
            d["id"] = snap.id
            out.append(d)
        return out
    with _lock:
        store = _local_read(collection)
    out = []
    for doc_id, d in store.items():
        d = dict(d)
        d["id"] = doc_id
        out.append(d)
    return out


def delete_doc(collection: str, doc_id: str) -> None:
    client = _get_firestore()
    if client:
        client.collection(collection).document(doc_id).delete()
        return
    with _lock:
        store = _local_read(collection)
        store.pop(doc_id, None)
        _local_write(collection, store)


def clear_collection(collection: str) -> int:
    """Delete every document in a collection. Returns the number deleted."""
    client = _get_firestore()
    if client:
        count = 0
        for snap in client.collection(collection).stream():
            snap.reference.delete()
            count += 1
        return count
    with _lock:
        store = _local_read(collection)
        count = len(store)
        _local_write(collection, {})
    return count
