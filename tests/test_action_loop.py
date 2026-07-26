"""Offline tests for the Action Loop: case state machine, monitored-metric
evaluation (mocked counts), playbook matching, email fill, brief sections.

Run:  python tests/test_action_loop.py   (no GCP access needed)
"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["USE_FALLBACK"] = "true"
sys.path.insert(0, str(Path(__file__).parent.parent))

import core.firestore_client as fsc

# Isolate the local JSON store into a temp dir.
fsc.LOCAL_STATE_PATH = Path(tempfile.mkdtemp(prefix="citymind_test_"))

from core import cases, metrics
from core.playbook import match_playbook, render_email, format_actions
from core.brief import _case_section, _playbook_section

PASS, FAIL = 0, 0


def check(name: str, cond: bool, detail: str = ""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


ANOMALY = {
    "id": "anomaly_001",
    "severity": "high",
    "borough": "BROOKLYN",
    "complaint_type": "Noise - Residential",
    "detected_date": "2021-10-30",
    "observed_count": 7240,
    "expected_count": 4380,
    "deviation_pct": 65.3,
    "label": "Test anomaly",
    "description": "Test description",
}

print("\n[1] Case upsert + state machine")
case = cases.upsert_case(ANOMALY)
check("upsert creates open case", case["status"] == "open")
case2 = cases.upsert_case(ANOMALY)
check("upsert is idempotent (1:1)", case2["id"] == case["id"]
      and len(cases.list_cases()) == 1)

case = cases.transition(case["id"], "investigating")
check("open -> investigating", case["status"] == "investigating")
try:
    cases.transition(case["id"], "closed")
    closed_ok = True
except ValueError:
    closed_ok = False
check("investigating -> closed allowed", closed_ok)
case = cases.get_case(case["id"])
case = cases.transition(case["id"], "reopened")
case = cases.transition(case["id"], "investigating")
case = cases.transition(case["id"], "actioned")
check("actioned_at recorded", bool(case.get("actioned_at")))
case = cases.transition(case["id"], "monitoring")
try:
    cases.transition(case["id"], "actioned")
    illegal = False
except ValueError:
    illegal = True
check("illegal transition rejected (monitoring -> actioned)", illegal)

print("\n[2] evaluate_metric — watchlist (mocked counts)")
_original_fetch = metrics._fetch_daily_counts

def _mock_counts_factory(mapping):
    def _mock(borough, complaint_type, start, end):
        return mapping
    return _mock

# Current window (2021-11-01..07) = 200/day, prior (10-25..31) = 100/day -> +100%
flat = {}
from datetime import date, timedelta
for i in range(7):
    flat[(date(2021, 10, 25) + timedelta(days=i)).isoformat()] = 100
    flat[(date(2021, 11, 1) + timedelta(days=i)).isoformat()] = 200
metrics._fetch_daily_counts = _mock_counts_factory(flat)
rule = metrics.make_watchlist_rule("BROOKLYN", "Noise - Residential", threshold_pct=20)
res = metrics.evaluate_metric(rule)
check("watchlist fires on +100% vs +20% threshold", res["fired"] and res["delta_pct"] == 100.0,
      str(res))

metrics._fetch_daily_counts = _mock_counts_factory(
    {k: 100 for k in flat})  # flat -> no fire
res = metrics.evaluate_metric(rule)
check("watchlist quiet when flat", not res["fired"], str(res))

print("\n[3] evaluate_metric — seasonality-aware outcome (mocked counts)")
anchor = date(2021, 10, 30)

def build_counts(seg_before, seg_after, seas_before, seas_after):
    counts = {}
    for i in range(1, 8):
        counts[(anchor - timedelta(days=i)).isoformat()] = seg_before
        counts[(anchor + timedelta(days=i)).isoformat()] = seg_after
        counts[(anchor - timedelta(days=i) - timedelta(days=28)).isoformat()] = seas_before
        counts[(anchor + timedelta(days=i) - timedelta(days=28)).isoformat()] = seas_after
    return counts

out_rule = {
    "id": "outcome_test", "kind": "outcome", "borough": "BROOKLYN",
    "complaint_type": "Noise - Residential", "window_days": 7,
    "case_id": case["id"], "anchor_date": anchor.isoformat(),
}

# Segment -40%, seasonal flat, citywide flat -> improved
seg = build_counts(100, 60, 100, 100)
def _mock_outcome(borough, complaint_type, start, end):
    return seg if borough else {k: 1000 for k in seg}
metrics._fetch_daily_counts = _mock_outcome
res = metrics.evaluate_metric(out_rule)
check("outcome improved (-40% beats flat baselines)",
      res["verdict"] == "improved", str(res))

# Segment -10% but seasonal also -10% -> no_improvement (seasonality controlled)
seg = build_counts(100, 90, 100, 90)
res = metrics.evaluate_metric(out_rule)
check("outcome no_improvement when drop matches seasonal pattern",
      res["verdict"] == "no_improvement", str(res))

# No data -> insufficient
seg = {}
res = metrics.evaluate_metric(out_rule)
check("outcome insufficient_data on empty windows",
      res["verdict"] == "insufficient_data", str(res))

metrics._fetch_daily_counts = _original_fetch

print("\n[3b] make_outcome_rule anchors at detection + response lag")
lag_rule = metrics.make_outcome_rule({"id": "lagtest", "anomaly": ANOMALY})
expected_anchor = (date(2021, 10, 30) + timedelta(days=metrics.RESPONSE_LAG_DAYS)).isoformat()
check("anchor = detected_date + lag", lag_rule["anchor_date"] == expected_anchor,
      lag_rule["anchor_date"])

print("\n[4] run_evaluation_cycle drives case transitions")
seg = build_counts(100, 60, 100, 100)
metrics._fetch_daily_counts = _mock_outcome
metrics.save_rule(dict(out_rule))
cycle = metrics.run_evaluation_cycle()
case = cases.get_case(case["id"])
check("monitoring -> closed on improved verdict",
      case["status"] == "closed"
      and any(t["to"] == "closed" for t in cycle["transitions"]),
      f"status={case['status']} transitions={cycle['transitions']}")
check("outcome stored on case", (case.get("outcome") or {}).get("verdict") == "improved")
metrics._fetch_daily_counts = _original_fetch

print("\n[5] Playbook matching + email fill")
pb = match_playbook("Noise - Residential")
check("noise playbook matched", pb.get("id") == "noise", pb.get("id"))
check("missed collection matched",
      match_playbook("Missed Collection").get("id") == "missed_collection")
check("heat matched", match_playbook("HEAT/HOT WATER").get("id") == "heat_hot_water")
check("unknown type falls back to default",
      match_playbook("Taxi Complaint").get("id") == "default")
check("playbook has checklist steps", len(format_actions(pb)) >= 3)

case_for_email = {"anomaly": ANOMALY,
                  "drills": {"top_zips": [{"incident_zip": "11211"}]}}
email = render_email(case_for_email, pb)
check("email fills borough", "Brooklyn" in email["subject"] or "Brooklyn" in email["body"])
check("email fills top zips", "11211" in email["body"])

from core.playbook import format_handoff_card
card_case = {
    "id": "brooklyn|noise_-_residential|2021-10-30",
    "anomaly": ANOMALY,
    "completed_steps": ["noise_0", "noise_1"],
    "drills": {
        "top_zips": [{"incident_zip": "11211", "complaint_count": 412}],
        "hour_of_day": [{"hour": 22, "complaint_count": 610}],
        "agencies": [{"agency_name": "NYPD", "complaint_count": 3120}],
    },
}
card = format_handoff_card(card_case, pb)
check("handoff card has case id", "brooklyn|noise_-_residential" in card)
check("handoff card has top zip + peak hour", "11211" in card and "22:00" in card)
check("handoff card lists steps with completion", "2/" in card and "[ASSIGN]" in card)

print("\n[5b] Email agent: template fallback + demo outbox")
from core.email_agent import draft_email, send_email, list_outbox, recipient_for

email_case = {"id": "brooklyn|noise_-_residential|2021-10-30",
              "anomaly": ANOMALY,
              "drills": {"top_zips": [{"incident_zip": "11211", "complaint_count": 412}]}}
draft = draft_email(email_case, pb)
check("fallback draft uses template", draft["drafted_by"] == "template")
check("draft has demo recipient", draft["to"].endswith(".demo.nyc"), draft["to"])
check("draft body fills case data", "Brooklyn" in draft["body"] and "11211" in draft["body"])

record = send_email(email_case["id"], draft)
check("send returns demo status", record["status"] == "sent (demo)")
outbox = list_outbox(email_case["id"])
check("outbox lists the sent email", len(outbox) == 1
      and outbox[0]["subject"] == draft["subject"])
check("outbox filter by case works", list_outbox("nonexistent") == [])

print("\n[6] Brief sections include cases + playbook steps")
brief_case = {
    "id": "brooklyn|noise_-_residential|2021-10-30",
    "status": "closed",
    "anomaly": ANOMALY,
    "playbook_id": "noise",
    "completed_steps": ["noise_0", "noise_1"],
    "outcome": {"verdict": "improved", "delta_pct": -40.0,
                "seasonal_delta_pct": 0.0, "citywide_delta_pct": 0.0},
    "notes": "Patrols adjusted on Oct 31.",
}
section = _case_section([brief_case])
check("case section cites status + verdict",
      "CLOSED" in section and "improved" in section)
pb_section = _playbook_section([brief_case])
check("playbook section lists steps with owner",
      "NYPD" in pb_section and "[ASSIGN]" in pb_section)

print("\n[7] SQL guard + handoff provider + re-action anchor + escalation playbooks")
from core.sql_guard import SqlGuardError, validate_sql
try:
    validate_sql("INSERT INTO t VALUES (1)")
    insert_blocked = False
except SqlGuardError:
    insert_blocked = True
check("sql_guard blocks INSERT", insert_blocked)

from core.handoff import DemoOutboxProvider, get_provider
check("default handoff is demo outbox",
      isinstance(get_provider(), DemoOutboxProvider))

# Re-action: second intervention shifts anchor by REACTION_SHIFT_DAYS
react_case = {
    "id": "react_test",
    "anomaly": ANOMALY,
    "interventions": [
        {"at": "2021-10-31T00:00:00+00:00", "by": "dashboard_user"},
        {"at": "2021-11-02T00:00:00+00:00", "by": "dashboard_user"},
    ],
}
r1 = metrics.make_outcome_rule({"id": "r1", "anomaly": ANOMALY, "interventions": []})
r2 = metrics.make_outcome_rule(react_case)
from datetime import date, timedelta
base = date(2021, 10, 30) + timedelta(days=metrics.RESPONSE_LAG_DAYS)
check("first intervention = detection + lag",
      r1["anchor_date"] == base.isoformat(), r1["anchor_date"])
check("second intervention shifts +7d",
      r2["anchor_date"] == (base + timedelta(days=metrics.REACTION_SHIFT_DAYS)).isoformat(),
      r2["anchor_date"])

# Thin window -> insufficient_data with confidence (before-window sum < MIN_BASELINE_COUNT)
thin = { (anchor - timedelta(days=i)).isoformat(): 0 for i in range(1, 8) }
thin.update({ (anchor + timedelta(days=i)).isoformat(): 1 for i in range(1, 8) })
def _mock_thin(borough, complaint_type, start, end):
    return thin if borough else {k: 100 for k in thin}
metrics._fetch_daily_counts = _mock_thin
res = metrics.evaluate_metric(out_rule)
check("thin baseline -> insufficient_data",
      res["verdict"] == "insufficient_data" and res.get("confidence") == "low",
      str(res))
metrics._fetch_daily_counts = _original_fetch

# Illegal transitions from closed
closed_case = cases.get_case(case["id"])
if closed_case and closed_case.get("status") == "closed":
    try:
        cases.transition(closed_case["id"], "actioned")
        illegal_from_closed = False
    except ValueError:
        illegal_from_closed = True
    check("illegal closed -> actioned rejected", illegal_from_closed)
else:
    check("settled case present for illegal-transition check",
          closed_case is not None, str(closed_case))

# New playbooks + escalation blocks
for pid in ("rodent", "water_leak", "street_condition", "noise", "missed_collection"):
    pb_x = match_playbook({
        "rodent": "Rodent",
        "water_leak": "Water Leak",
        "street_condition": "Street Condition",
        "noise": "Noise - Residential",
        "missed_collection": "Missed Collection",
    }[pid])
    check(f"playbook {pid} has escalation v2",
          bool((pb_x.get("escalation") or {}).get("steps")),
          str(pb_x.get("id")))

from core.evidence import build_evidence_pack
pack = build_evidence_pack(brief_case, pb)
check("evidence pack is non-empty zip", pack[:2] == b"PK" and len(pack) > 100)

print(f"\nResults: {PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
