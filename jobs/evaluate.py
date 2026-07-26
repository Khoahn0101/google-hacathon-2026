"""Cloud Scheduler / Cloud Run Job entrypoint for outcome + watchlist evaluation.

Usage:
  python -m jobs.evaluate

Designed to be invoked without Streamlit — same pure cycle as page-load eval.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

# Allow `python -m jobs.evaluate` from repo root.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    from core.metrics import run_evaluation_cycle

    try:
        cycle = run_evaluation_cycle()
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}))
        return 1

    summary = {
        "ok": True,
        "results": len(cycle.get("results") or []),
        "transitions": cycle.get("transitions") or [],
    }
    print(json.dumps(summary, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
