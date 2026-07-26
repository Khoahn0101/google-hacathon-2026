"""Scan real BQ data for (borough, complaint_type, anchor_date) combos where the
seasonality-aware outcome check returns 'improved' — used to curate an honest
success-story demo case.
"""
import os
import sys
from pathlib import Path

os.environ["USE_FALLBACK"] = "false"
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.metrics import evaluate_metric

CANDIDATES = [
    # (borough, complaint_type, anchor_date)
    ("BROOKLYN", "Missed Collection", "2021-10-30"),
    ("BROOKLYN", "Missed Collection", "2021-10-28"),
    ("STATEN ISLAND", "Missed Collection", "2021-10-30"),
    ("QUEENS", "Missed Collection", "2021-10-30"),
    ("BROOKLYN", "Noise - Residential", "2021-10-31"),
    ("MANHATTAN", "Noise - Residential", "2021-10-31"),
    ("BRONX", "Noise - Residential", "2021-10-31"),
    ("BROOKLYN", "Illegal Parking", "2021-10-30"),
    ("MANHATTAN", "Illegal Parking", "2021-10-30"),
    ("BRONX", "HEAT/HOT WATER", "2021-10-25"),
    ("BRONX", "HEAT/HOT WATER", "2021-10-30"),
    ("BROOKLYN", "HEAT/HOT WATER", "2021-10-30"),
    ("QUEENS", "Blocked Driveway", "2021-10-30"),
    ("BROOKLYN", "Derelict Vehicles", "2021-10-28"),
    ("QUEENS", "Noise - Street/Sidewalk", "2021-10-31"),
]

improved = []
for borough, ctype, anchor in CANDIDATES:
    rule = {
        "id": f"scan_{borough}_{ctype}_{anchor}".lower().replace(" ", "_"),
        "kind": "outcome",
        "borough": borough,
        "complaint_type": ctype,
        "window_days": 7,
        "case_id": None,
        "anchor_date": anchor,
    }
    try:
        res = evaluate_metric(rule)
        tag = res["verdict"]
        print(f"{borough:15s} {ctype:28s} {anchor}  "
              f"treat={res['delta_pct']:+7.1f}%  seas={res['seasonal_delta_pct']:+7.1f}%  "
              f"city={res['citywide_delta_pct']:+7.1f}%  -> {tag}")
        if tag == "improved":
            improved.append((borough, ctype, anchor, res))
    except Exception as e:
        print(f"{borough:15s} {ctype:28s} {anchor}  ERROR {e}")

print("\nIMPROVED COMBOS:")
for borough, ctype, anchor, res in improved:
    print(f"  {borough} / {ctype} / {anchor}: "
          f"treatment {res['delta_pct']:+.1f}% vs seasonal {res['seasonal_delta_pct']:+.1f}% "
          f"/ citywide {res['citywide_delta_pct']:+.1f}%")
