"""NL-to-SQL golden structural suite (offline) + optional live eval.

Offline (CI default):
  - validate fixture expected_sql through sql_guard
  - enforce must_contain / must_not_contain / map vs aggregate heuristics
  - reject adversarial raw SQL via guard_must_reject_raw

Live (local only):
  set RUN_LIVE_SQL_EVAL=1 to call generate_sql + validate_sql
  set RUN_LIVE_SQL_EVAL=1 and RUN_LIVE_BQ=1 to also run_query and check row shape

Run:  python tests/test_nl_to_sql_golden.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from core.sql_guard import SqlGuardError, validate_sql

PASS, FAIL = 0, 0
CASES_PATH = Path(__file__).parent / "golden" / "nl_to_sql_cases.json"
LIVE = os.getenv("RUN_LIVE_SQL_EVAL", "").lower() in ("1", "true", "yes")
LIVE_BQ = os.getenv("RUN_LIVE_BQ", "").lower() in ("1", "true", "yes")


def check(name: str, cond: bool, detail: str = ""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def _assert_structure(case: dict, sql: str) -> None:
    cid = case["id"]
    upper = sql.upper()
    for token in case.get("must_contain") or []:
        check(f"{cid} contains {token!r}", token.lower() in sql.lower(), sql[:120])
    for token in case.get("must_not_contain") or []:
        check(f"{cid} lacks {token!r}", token.lower() not in sql.lower(), sql[:120])

    if case.get("expect_map"):
        check(f"{cid} map has latitude", "latitude" in sql.lower())
        check(f"{cid} map has longitude", "longitude" in sql.lower())
    if case.get("expect_aggregate"):
        check(f"{cid} aggregate uses COUNT or AVG", "COUNT" in upper or "AVG" in upper)

    # Frozen-data discipline: prefer anchored date over CURRENT_* clocks.
    if "INTERVAL" in upper and "2021-11-08" not in sql:
        check(f"{cid} interval queries anchor 2021-11-08", False, "missing anchor date")


def main() -> int:
    payload = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    cases = payload["cases"]
    print(f"\n[nl_to_sql_golden] {len(cases)} cases · live={LIVE} · live_bq={LIVE_BQ}")

    for case in cases:
        cid = case["id"]
        expected = case.get("expected_sql") or ""

        # Guard rejects adversarial raw payloads when provided.
        raw_bad = case.get("guard_must_reject_raw")
        if raw_bad:
            rejected = False
            try:
                validate_sql(raw_bad)
            except SqlGuardError:
                rejected = True
            check(f"{cid} guard rejects adversarial raw", rejected)

        # Structural pass on fixture SQL.
        try:
            cleaned = validate_sql(expected)
            check(f"{cid} expected_sql passes guard", True)
        except SqlGuardError as e:
            check(f"{cid} expected_sql passes guard", False, str(e))
            continue

        _assert_structure(case, cleaned)

        if not LIVE:
            continue

        # Optional live Gemini generation.
        try:
            from core.nl_to_sql import generate_sql
            generated = generate_sql(case["question"])
            cleaned_gen = validate_sql(generated)
            check(f"{cid} live generate_sql passes guard", True)
            _assert_structure(case, cleaned_gen)
            # Soft similarity: share at least one must_contain token set already checked.

            if LIVE_BQ:
                from core.bq_client import run_query
                rows = run_query(cleaned_gen)
                check(f"{cid} live BQ returns rows", isinstance(rows, list))
                if case.get("expect_map") and rows:
                    keys = {k.lower() for k in rows[0].keys()}
                    check(f"{cid} live map rows have coords", "latitude" in keys and "longitude" in keys)
        except Exception as e:
            check(f"{cid} live eval", False, str(e))

    print(f"\nResults: {PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
