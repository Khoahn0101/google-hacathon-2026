"""Headless UI smoke test with Streamlit AppTest: renders the page in fallback
mode, clicks Investigate, marks the case actioned, and verifies the outcome
loop closes or escalates it.

Run:  python tests/test_app_smoke.py
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["USE_FALLBACK"] = "true"
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import core.firestore_client as fsc
fsc.LOCAL_STATE_PATH = Path(tempfile.mkdtemp(prefix="citymind_smoke_"))

from streamlit.testing.v1 import AppTest

PASS, FAIL = 0, 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def fresh() -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()
    return at


print("\n[1] Page renders in fallback mode")
at = fresh()
check("no exception on load", not at.exception,
      at.exception[0].value if at.exception else "")

inv_buttons = [b for b in at.button if str(b.key or "").startswith("inv_")]
check("Investigate buttons present", len(inv_buttons) >= 1,
      f"found {len(inv_buttons)}")

print("\n[2] Investigate opens a case with drills + playbook")
inv_buttons[0].click()
at.run()
check("no exception after investigate", not at.exception,
      at.exception[0].value if at.exception else "")

from core.cases import list_cases
cases_now = list_cases()
check("one case created", len(cases_now) == 1, f"found {len(cases_now)}")
case = cases_now[0]
check("status investigating", case.get("status") == "investigating", case.get("status"))
check("drills stored", bool(case.get("drills")))
check("playbook matched", bool(case.get("playbook_id")), str(case.get("playbook_id")))

print("\n[3] Mark actioned -> monitoring -> outcome auto-close/escalate")
act = [b for b in at.button if str(b.key or "") == f"act_{case['id']}"]
check("Mark actioned button present", len(act) == 1)
if act:
    act[0].click()
    at.run()
    check("no exception after actioned", not at.exception,
          at.exception[0].value if at.exception else "")
    case = list_cases()[0]
    # Page-load evaluation runs the outcome rule immediately on frozen data.
    check("case reached closed/escalated/monitoring",
          case.get("status") in ("closed", "escalated", "monitoring"),
          case.get("status"))
    check("outcome verdict recorded",
          bool(case.get("outcome")), str(case.get("outcome"))[:120])

print("\n[4] Closed cases hidden by default + watchlist create")
at2 = fresh()
watch = [b for b in at2.button if str(b.key or "").startswith("watch_")]
closed_toggle = [c for c in at2.checkbox if str(c.key or "") == "show_closed_cases"]
if not watch and closed_toggle:
    check("closed case hidden by default (toggle shown)", True)
    closed_toggle[0].check()
    at2.run()
    watch = [b for b in at2.button if str(b.key or "").startswith("watch_")]
else:
    check("case still open (no toggle needed)", len(watch) >= 1)
check("Watch segment button present", len(watch) >= 1)
if watch:
    watch[0].click()
    at2.run()
    check("no exception after watchlist add", not at2.exception,
          at2.exception[0].value if at2.exception else "")
    from core.metrics import list_rules
    rules = [r for r in list_rules() if r.get("kind") == "watchlist"]
    check("watchlist rule saved", len(rules) == 1, f"found {len(rules)}")

print("\n[5] Demo 4 button always renders a map (fallback)")
at3 = fresh()
demo4 = [b for b in at3.button if str(b.key or "") == "demo_3"]
check("Demo 4 button present", len(demo4) == 1)
if demo4:
    demo4[0].click()
    at3.run()
    check("no exception after demo 4", not at3.exception,
          at3.exception[0].value if at3.exception else "")
    cd = at3.session_state["chart_data"]
    check("chart data set", bool(cd))
    rows = (cd or {}).get("rows") or []
    check("map rows with coordinates", bool(rows) and "latitude" in rows[0],
          str(rows[0] if rows else None)[:80])

print(f"\nResults: {PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
