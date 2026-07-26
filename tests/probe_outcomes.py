"""Quick probe: outcome verdicts for the current real anomalies."""
import os
import sys
from pathlib import Path

os.environ["USE_FALLBACK"] = "false"
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.anomaly import get_anomalies
from core.metrics import make_outcome_rule, evaluate_metric, get_outcome_series

anoms = get_anomalies()
for a in anoms[:3]:
    rule = make_outcome_rule({"id": "probe", "anomaly": a})
    res = evaluate_metric(rule)
    print(f"{a['detected_date']}  {a['borough'][:12]:12s} {a['complaint_type'][:22]:22s} "
          f"anchor={rule['anchor_date']} -> {res['verdict']:15s} "
          f"treat {res['delta_pct']:+7.1f}%  seas {res['seasonal_delta_pct']:+7.1f}%  "
          f"city {res['citywide_delta_pct']:+7.1f}%")

s = get_outcome_series(make_outcome_rule({"id": "x", "anomaly": anoms[0]}))
print("series points:", len(s["points"]), "anchor", s["anchor"],
      "before", s["before"], "after", s["after"])
