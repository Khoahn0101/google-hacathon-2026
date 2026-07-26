"""Data provenance for Live / Demo / Degraded modes.

Rules:
  - USE_FALLBACK=true  → demo (canned data OK, banner says Demo)
  - USE_FALLBACK=false → live; on GCP failure do NOT serve canned KPIs/anomalies/forecast
  - Soft fallbacks (email template, static suggestion chips) must not flip mode to Live
"""
from __future__ import annotations

import os
import threading
from typing import Literal

Mode = Literal["demo", "live", "degraded"]

_lock = threading.Lock()
_reasons: list[str] = []


def use_fallback() -> bool:
    return os.getenv("USE_FALLBACK", "false").lower() == "true"


def reset_reasons() -> None:
    with _lock:
        _reasons.clear()


def note_degraded(reason: str) -> None:
    """Record a live-path failure. No-op in demo mode."""
    if use_fallback():
        return
    reason = (reason or "").strip()
    if not reason:
        return
    with _lock:
        if reason not in _reasons:
            _reasons.append(reason)


def get_reasons() -> list[str]:
    with _lock:
        return list(_reasons)


def get_mode() -> Mode:
    if use_fallback():
        return "demo"
    if get_reasons():
        return "degraded"
    return "live"


def snapshot() -> dict:
    return {
        "mode": get_mode(),
        "reasons": get_reasons(),
        "use_fallback": use_fallback(),
    }
