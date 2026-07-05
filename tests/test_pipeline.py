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

print("=" * 70)
print("4) Forecast (ML.FORECAST)")
from core.forecast import get_forecast
fc = get_forecast()
assert fc["actuals"] and fc["forecast"], "forecast returned empty series"
print(f"actuals: {len(fc['actuals'])} days, forecast: {len(fc['forecast'])} days")
print(f"  last actual:    {fc['actuals'][-1]}")
print(f"  first forecast: {fc['forecast'][0]}")

print("=" * 70)
print("5) Follow-up suggestions")
from core.suggest import suggest_followups
sugs = suggest_followups(
    "Which boroughs had the most complaints last month?",
    "Brooklyn led with 75,492 complaints, followed by Queens and Manhattan.",
)
assert len(sugs) == 3, f"expected 3 suggestions, got {len(sugs)}"
for s in sugs:
    print(f"  - {s}")

print("PIPELINE OK")
