"""Offline tests: silent fallback must not serve canned KPIs when live fails.

Run:  python tests/test_data_mode.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

PASS, FAIL = 0, 0


def check(name: str, cond: bool, detail: str = ""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  OK   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name} {detail}")


def _fallback_kpi_total() -> int:
    data = json.loads((ROOT / "data" / "fallback" / "query_result.json").read_text())
    return int(data["kpis"]["total_complaints_30d"])


print("\n[data_mode] demo vs live failure")

# --- Demo mode still loads canned data ---
os.environ["USE_FALLBACK"] = "true"
from core import data_mode
from core import bq_client, anomaly, forecast

data_mode.reset_reasons()
check("demo mode flag", data_mode.get_mode() == "demo")

kpis_demo = bq_client.get_kpis()
check(
    "demo get_kpis returns canned total",
    kpis_demo.get("total_complaints_30d") == _fallback_kpi_total(),
    f"got {kpis_demo.get('total_complaints_30d')}",
)
anoms_demo = anomaly.get_anomalies()
check("demo get_anomalies non-empty", len(anoms_demo) > 0)
fc_demo = forecast.get_forecast()
check(
    "demo get_forecast has actuals+forecast",
    bool(fc_demo.get("actuals") and fc_demo.get("forecast")),
)

# --- Live mode: mocked BQ failure must NOT return canned KPIs ---
os.environ["USE_FALLBACK"] = "false"
os.environ["GOOGLE_CLOUD_PROJECT"] = "fake-project-for-test"
data_mode.reset_reasons()
check("live mode before failure", data_mode.get_mode() == "live")

with patch("google.cloud.bigquery.Client") as mock_client_cls:
    mock_client = MagicMock()
    mock_client.query.side_effect = RuntimeError("BQ unavailable")
    mock_client_cls.return_value = mock_client

    kpis_live_fail = bq_client.get_kpis()
    check("live failure returns empty kpis", kpis_live_fail == {}, f"got {kpis_live_fail}")
    check(
        "live failure does not return canned KPI total",
        kpis_live_fail.get("total_complaints_30d") != _fallback_kpi_total(),
    )
    check("live failure notes degraded", data_mode.get_mode() == "degraded")
    check("degraded reason mentions kpis", any("kpis" in r for r in data_mode.get_reasons()))

data_mode.reset_reasons()
with patch("google.cloud.bigquery.Client") as mock_client_cls:
    mock_client = MagicMock()
    mock_client.query.side_effect = RuntimeError("BQML unavailable")
    mock_client_cls.return_value = mock_client

    anoms_fail = anomaly.get_anomalies()
    check("live anomaly failure returns []", anoms_fail == [])
    # Ensure we did not load fallback file content (fallback anomalies have labels).
    check(
        "live anomaly failure is not canned list",
        not any("Missed" in str(a.get("complaint_type", "")) for a in anoms_fail)
        or anoms_fail == [],
    )
    check("anomaly failure degrades", data_mode.get_mode() == "degraded")

data_mode.reset_reasons()
with patch("google.cloud.bigquery.Client") as mock_client_cls:
    mock_client = MagicMock()
    mock_client.query.side_effect = RuntimeError("forecast unavailable")
    mock_client_cls.return_value = mock_client

    fc_fail = forecast.get_forecast()
    check(
        "live forecast failure returns empty series",
        fc_fail == {"actuals": [], "forecast": []},
        f"got {fc_fail}",
    )
    check("forecast failure degrades", data_mode.get_mode() == "degraded")

print(f"\nResults: {PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
