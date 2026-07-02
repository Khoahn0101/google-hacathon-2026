"""Diagnostic: KPIs, anomalies, and brief generation end-to-end."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

print("=" * 70)
print("1) KPIs")
from core.bq_client import get_kpis
kpis = get_kpis()
print(kpis)

print("=" * 70)
print("2) Anomalies (BQML)")
from core.anomaly import get_anomalies
anomalies = get_anomalies()
for a in anomalies:
    print(f"  [{a['severity'].upper()}] {a['label']} -- {a['description']}")

print("=" * 70)
print("3) Decision brief")
from core.brief import generate_brief
history = [{"question": "Which boroughs had the most complaints last month?",
            "answer_summary": "Brooklyn leads with the highest complaint volume."}]
brief = generate_brief(history, anomalies, kpis)
print(brief[:600])
print("...")
print("PIPELINE OK")
