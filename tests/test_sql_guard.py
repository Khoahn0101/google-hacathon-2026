"""Unit tests for SQL guardrails.

Run:  python tests/test_sql_guard.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.sql_guard import SqlGuardError, validate_sql

PASS, FAIL = 0, 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


print("\n[sql_guard] accept / reject")
ok = validate_sql("SELECT borough, COUNT(*) c FROM t GROUP BY 1")
check("adds LIMIT when missing", "LIMIT 500" in ok.upper())
check("accepts WITH", bool(validate_sql("WITH x AS (SELECT 1 a) SELECT * FROM x")))

try:
    validate_sql("DROP TABLE t")
    bad = False
except SqlGuardError:
    bad = True
check("rejects DROP", bad)

try:
    validate_sql("SELECT 1; SELECT 2")
    multi = False
except SqlGuardError:
    multi = True
check("rejects multi-statement", multi)

try:
    validate_sql("DELETE FROM t WHERE 1=1")
    dml = False
except SqlGuardError:
    dml = True
check("rejects DELETE", dml)

capped = validate_sql("SELECT * FROM t LIMIT 9999")
check("caps oversized LIMIT", "LIMIT 500" in capped.upper())

print(f"\nResults: {PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
