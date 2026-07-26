"""Live verification of the action loop against real GCP:
Firestore round trip, templated BQ drills, and metric evaluation.

Run:  python tests/test_action_loop_live.py   (needs gcloud ADC)
"""
import os
import sys
from pathlib import Path

os.environ["USE_FALLBACK"] = "false"
sys.path.insert(0, str(Path(__file__).parent.parent))

print("[1] Firestore round trip")
from core.firestore_client import set_doc, get_doc, delete_doc, _get_firestore

client = _get_firestore()
print("  Firestore client:", "LIVE" if client else "LOCAL-JSON FALLBACK")
set_doc("cases", "_livetest", {"status": "open", "probe": True})
doc = get_doc("cases", "_livetest")
print("  write/read:", "OK" if doc and doc.get("probe") else "FAILED")
delete_doc("cases", "_livetest")
print("  delete:", "OK" if get_doc("cases", "_livetest") is None else "FAILED")

print("\n[2] Real anomaly -> templated drills")
from core.anomaly import get_anomalies
from core.investigate import run_drills, summarize_drills

anomalies = get_anomalies()
print(f"  {len(anomalies)} anomalies; first: {anomalies[0]['label']}")
drills = run_drills(anomalies[0])
for name, rows in drills.items():
    print(f"  drill {name}: {len(rows)} rows; first: {rows[0] if rows else '-'}")
print("  summary:", summarize_drills(anomalies[0], drills))

print("\n[3] Watchlist metric vs real BQ")
from core.metrics import make_watchlist_rule, evaluate_metric, make_outcome_rule

rule = make_watchlist_rule("BROOKLYN", None, threshold_pct=20)
res = evaluate_metric(rule)
print(f"  watchlist: observed={res['observed']:,} baseline={res['baseline']:,} "
      f"delta={res['delta_pct']:+.1f}% fired={res['fired']}")

print("\n[4] Outcome metric vs real BQ (seasonality-aware)")
fake_case = {"id": "livetest", "anomaly": anomalies[0]}
orule = make_outcome_rule(fake_case)
ores = evaluate_metric(orule)
print(f"  outcome: verdict={ores['verdict']} treatment={ores['delta_pct']:+.1f}% "
      f"seasonal={ores['seasonal_delta_pct']:+.1f}% citywide={ores['citywide_delta_pct']:+.1f}%")
print("  detail:", ores["detail"])

print("\nAll live checks completed.")
