import os
import json
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

USE_FALLBACK = os.getenv("USE_FALLBACK", "false").lower() == "true"
FALLBACK_PATH = Path(__file__).parent.parent / "data" / "fallback"


def run_query(sql: str) -> list[dict]:
    """Execute a BigQuery SQL query and return rows as a list of dicts."""
    if USE_FALLBACK:
        return []

    try:
        from google.cloud import bigquery

        project = os.getenv("GOOGLE_CLOUD_PROJECT")
        client = bigquery.Client(project=project)
        query_job = client.query(sql)
        results = query_job.result()
        rows = [dict(row) for row in results]
        return rows
    except Exception as e:
        print(f"[BQ ERROR] {e}")
        return []


def get_kpis() -> dict:
    """Return high-level KPI metrics for the sidebar."""
    if USE_FALLBACK:
        fallback = json.loads((FALLBACK_PATH / "query_result.json").read_text())
        return fallback.get("kpis", {})

    # The public dataset is frozen: newest record is 2021-11-08, so all
    # "recent" windows must be anchored to that date, not CURRENT_TIMESTAMP().
    sql = """
    SELECT
      COUNT(*) AS total_complaints,
      COUNTIF(status = 'Open') AS open_cases,
      AVG(TIMESTAMP_DIFF(
        COALESCE(closed_date, TIMESTAMP '2021-11-08 00:00:00 UTC'),
        created_date, HOUR
      )) AS avg_resolution_hours,
      APPROX_TOP_COUNT(borough, 1)[OFFSET(0)].value AS most_active_borough
    FROM `bigquery-public-data.new_york_311.311_service_requests`
    WHERE created_date >= TIMESTAMP_SUB(TIMESTAMP '2021-11-08 00:00:00 UTC', INTERVAL 30 DAY)
    """
    rows = run_query(sql)
    if rows:
        r = rows[0]
        return {
            "total_complaints_30d": int(r.get("total_complaints", 0)),
            "open_cases": int(r.get("open_cases", 0)),
            "avg_resolution_hours": round(float(r.get("avg_resolution_hours") or 0), 1),
            "most_active_borough": r.get("most_active_borough", "N/A"),
        }
    fallback = json.loads((FALLBACK_PATH / "query_result.json").read_text())
    return fallback.get("kpis", {})
