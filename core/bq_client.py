import os
import json
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from .data_mode import note_degraded, use_fallback

FALLBACK_PATH = Path(__file__).parent.parent / "data" / "fallback"
MAX_BYTES_BILLED = 5_000_000_000


def run_query(sql: str, *, skip_guard: bool = False) -> list[dict]:
    """Execute a BigQuery SQL query and return rows as a list of dicts.

    By default applies sql_guard validation and maximum_bytes_billed.
    Internal KPI/templated callers that already ship trusted SQL may pass
    skip_guard=True (still billed-capped).
    """
    from .sql_guard import SqlGuardError, validate_sql

    if not skip_guard:
        try:
            sql = validate_sql(sql)
        except SqlGuardError:
            raise

    if use_fallback():
        return []

    try:
        from google.cloud import bigquery

        project = os.getenv("GOOGLE_CLOUD_PROJECT")
        client = bigquery.Client(project=project)
        job_config = bigquery.QueryJobConfig(maximum_bytes_billed=MAX_BYTES_BILLED)
        query_job = client.query(sql, job_config=job_config)
        results = query_job.result()
        rows = [dict(row) for row in results]
        # Stash billing on the function for callers that want audit metadata.
        run_query.last_bytes_billed = getattr(query_job, "total_bytes_billed", None)
        run_query.last_sql = sql
        return rows
    except Exception as e:
        print(f"[BQ ERROR] {e}")
        note_degraded(f"bigquery: {e}")
        run_query.last_bytes_billed = None
        run_query.last_sql = sql
        raise


run_query.last_bytes_billed = None
run_query.last_sql = ""


def get_kpis() -> dict:
    """Return high-level KPI metrics for the sidebar."""
    if use_fallback():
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
    try:
        rows = run_query(sql, skip_guard=True)
    except Exception as e:
        note_degraded(f"kpis: {e}")
        return {}
    if rows:
        r = rows[0]
        return {
            "total_complaints_30d": int(r.get("total_complaints", 0)),
            "open_cases": int(r.get("open_cases", 0)),
            "avg_resolution_hours": round(float(r.get("avg_resolution_hours") or 0), 1),
            "most_active_borough": r.get("most_active_borough", "N/A"),
        }
    note_degraded("kpis: empty BigQuery result")
    return {}
