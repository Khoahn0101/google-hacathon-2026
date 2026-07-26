"""Investigation drill-downs: templated, parameterized BigQuery (no NL-to-SQL).

Given an anomaly (borough, complaint_type, detected_date), run fixed drills:
  - top ZIPs near the detected date
  - hour-of-day distribution
  - agency breakdown
  - peer-day volume +/- 14 days for visual context
"""
import os
import json
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from .data_mode import note_degraded, use_fallback

FALLBACK_PATH = Path(__file__).parent.parent / "data" / "fallback"
GCP_PROJECT = os.getenv("GOOGLE_CLOUD_PROJECT", "")

TABLE = "`bigquery-public-data.new_york_311.311_service_requests`"

# Filters degrade gracefully: "Citywide" / "All complaints" anomalies drill
# without the borough / complaint_type predicate.
_DRILLS = {
    "top_zips": """
        SELECT incident_zip, COUNT(*) AS complaint_count
        FROM {table}
        WHERE DATE(created_date) BETWEEN DATE_SUB(@detected_date, INTERVAL 3 DAY)
                                     AND DATE_ADD(@detected_date, INTERVAL 1 DAY)
          AND incident_zip IS NOT NULL AND incident_zip != ''
          {borough_filter} {type_filter}
        GROUP BY incident_zip
        ORDER BY complaint_count DESC
        LIMIT 10
    """,
    "hour_of_day": """
        SELECT EXTRACT(HOUR FROM created_date) AS hour, COUNT(*) AS complaint_count
        FROM {table}
        WHERE DATE(created_date) BETWEEN DATE_SUB(@detected_date, INTERVAL 3 DAY)
                                     AND DATE_ADD(@detected_date, INTERVAL 1 DAY)
          {borough_filter} {type_filter}
        GROUP BY hour
        ORDER BY hour
    """,
    "agencies": """
        SELECT agency_name, COUNT(*) AS complaint_count
        FROM {table}
        WHERE DATE(created_date) BETWEEN DATE_SUB(@detected_date, INTERVAL 3 DAY)
                                     AND DATE_ADD(@detected_date, INTERVAL 1 DAY)
          {borough_filter} {type_filter}
        GROUP BY agency_name
        ORDER BY complaint_count DESC
        LIMIT 8
    """,
    "peer_days": """
        SELECT DATE(created_date) AS date, COUNT(*) AS complaint_count
        FROM {table}
        WHERE DATE(created_date) BETWEEN DATE_SUB(@detected_date, INTERVAL 14 DAY)
                                     AND DATE_ADD(@detected_date, INTERVAL 14 DAY)
          {borough_filter} {type_filter}
        GROUP BY date
        ORDER BY date
    """,
    "resolution_hours": """
        SELECT
          COUNT(*) AS closed_count,
          AVG(TIMESTAMP_DIFF(closed_date, created_date, HOUR)) AS avg_resolution_hours,
          APPROX_QUANTILES(TIMESTAMP_DIFF(closed_date, created_date, HOUR), 100)[OFFSET(50)]
            AS median_resolution_hours
        FROM {table}
        WHERE DATE(created_date) BETWEEN DATE_SUB(@detected_date, INTERVAL 3 DAY)
                                     AND DATE_ADD(@detected_date, INTERVAL 1 DAY)
          AND closed_date IS NOT NULL
          {borough_filter} {type_filter}
    """,
    "repeat_addresses": """
        SELECT incident_address, incident_zip, COUNT(*) AS complaint_count
        FROM {table}
        WHERE DATE(created_date) BETWEEN DATE_SUB(@detected_date, INTERVAL 3 DAY)
                                     AND DATE_ADD(@detected_date, INTERVAL 1 DAY)
          AND incident_address IS NOT NULL AND incident_address != ''
          {borough_filter} {type_filter}
        GROUP BY incident_address, incident_zip
        ORDER BY complaint_count DESC
        LIMIT 10
    """,
}


def _filters(anomaly: dict) -> tuple[str, str, dict]:
    """Build optional borough/type predicates + query params."""
    params = {}
    borough = (anomaly.get("borough") or "").strip()
    ctype = (anomaly.get("complaint_type") or "").strip()

    borough_filter = ""
    if borough and borough.lower() not in ("citywide", "unknown", ""):
        borough_filter = "AND UPPER(borough) = @borough"
        params["borough"] = borough.upper()

    type_filter = ""
    if ctype and ctype.lower() not in ("all complaints", "unknown", ""):
        type_filter = "AND complaint_type = @complaint_type"
        params["complaint_type"] = ctype

    return borough_filter, type_filter, params


def run_drills(anomaly: dict) -> dict:
    """Run all drill queries for an anomaly. Returns {drill_name: rows}."""
    if use_fallback():
        return _load_fallback_drills()

    if not GCP_PROJECT:
        note_degraded("investigate: GOOGLE_CLOUD_PROJECT not set")
        raise RuntimeError("GOOGLE_CLOUD_PROJECT not set; cannot run live drills")

    try:
        from google.cloud import bigquery

        client = bigquery.Client(project=GCP_PROJECT)
        borough_filter, type_filter, params = _filters(anomaly)
        detected_date = str(anomaly.get("detected_date", ""))[:10]

        results = {}
        for name, template in _DRILLS.items():
            sql = template.format(
                table=TABLE,
                borough_filter=borough_filter,
                type_filter=type_filter,
            )
            job_params = [
                bigquery.ScalarQueryParameter("detected_date", "DATE", detected_date)
            ]
            for pname, pval in params.items():
                job_params.append(
                    bigquery.ScalarQueryParameter(pname, "STRING", pval)
                )
            job = client.query(
                sql,
                job_config=bigquery.QueryJobConfig(
                    query_parameters=job_params,
                    maximum_bytes_billed=5_000_000_000,
                ),
            )
            # Coerce dates/decimals to JSON-safe types (Firestore rejects
            # datetime.date, and the local store serializes to JSON).
            results[name] = [
                {k: (v if isinstance(v, (int, float, str, bool, type(None))) else str(v))
                 for k, v in dict(r).items()}
                for r in job.result()
            ]
        return results

    except Exception as e:
        print(f"[INVESTIGATE ERROR] {e}")
        note_degraded(f"investigate: {e}")
        raise


def summarize_drills(anomaly: dict, drills: dict) -> str:
    """Short human-readable summary of drill results for chat / case notes."""
    parts = []
    zips = drills.get("top_zips") or []
    if zips:
        top = zips[0]
        parts.append(f"Top ZIP: {top.get('incident_zip')} "
                     f"({int(top.get('complaint_count', 0)):,} complaints)")
    hours = drills.get("hour_of_day") or []
    if hours:
        peak = max(hours, key=lambda h: h.get("complaint_count", 0))
        parts.append(f"Peak hour: {int(peak.get('hour', 0)):02d}:00")
    agencies = drills.get("agencies") or []
    if agencies:
        parts.append(f"Lead agency: {agencies[0].get('agency_name')}")
    res = (drills.get("resolution_hours") or [{}])[0]
    if res.get("avg_resolution_hours") is not None:
        parts.append(
            f"Avg resolution: {float(res['avg_resolution_hours']):.1f}h "
            f"({int(res.get('closed_count') or 0)} closed)"
        )
    addrs = drills.get("repeat_addresses") or []
    if addrs:
        parts.append(
            f"Top address: {addrs[0].get('incident_address')} "
            f"({int(addrs[0].get('complaint_count', 0)):,})"
        )
    return " | ".join(parts) if parts else "No drill data available."


def _load_fallback_drills() -> dict:
    path = FALLBACK_PATH / "drills.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}
