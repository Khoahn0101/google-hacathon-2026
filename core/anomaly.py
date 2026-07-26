import os
import json
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from .data_mode import note_degraded, use_fallback

FALLBACK_PATH = Path(__file__).parent.parent / "data" / "fallback"
BQ_DATASET = os.getenv("BQ_DATASET", "citymind")
GCP_PROJECT = os.getenv("GOOGLE_CLOUD_PROJECT", "")

# The public NY 311 dataset is frozen; its newest record is 2021-11-08.
DATA_END = "2021-11-08"


def get_anomalies() -> list[dict]:
    """Fetch anomalies from BigQuery ML, or canned data in demo mode."""
    if use_fallback():
        return _load_fallback()

    if not GCP_PROJECT:
        note_degraded("anomalies: GOOGLE_CLOUD_PROJECT not set")
        return []

    try:
        from google.cloud import bigquery

        client = bigquery.Client(project=GCP_PROJECT)
        model_ref = f"`{GCP_PROJECT}.{BQ_DATASET}.complaint_forecast`"

        # The model is a citywide daily series, so anomalies are detected on
        # training data, restricted to the last 90 days of available history.
        detect_sql = f"""
        WITH anomalous_days AS (
          SELECT
            DATE(date) AS detected_date,
            complaint_count AS observed_count,
            lower_bound,
            upper_bound,
            anomaly_probability
          FROM ML.DETECT_ANOMALIES(
            MODEL {model_ref},
            STRUCT(0.9 AS anomaly_prob_threshold)
          )
          WHERE is_anomaly = TRUE
            AND DATE(date) >= DATE_SUB(DATE '{DATA_END}', INTERVAL 90 DAY)
            -- the final day of the dataset is partial (cuts off ~2 AM) and
            -- would always register as a false "volume collapse" anomaly
            AND DATE(date) < DATE '{DATA_END}'
          ORDER BY anomaly_probability DESC
          LIMIT 5
        ),
        top_driver AS (
          SELECT
            DATE(created_date) AS detected_date,
            borough,
            complaint_type,
            COUNT(*) AS driver_count
          FROM `bigquery-public-data.new_york_311.311_service_requests`
          WHERE DATE(created_date) IN (SELECT detected_date FROM anomalous_days)
            AND borough IS NOT NULL AND borough != 'Unspecified'
          GROUP BY detected_date, borough, complaint_type
          QUALIFY ROW_NUMBER() OVER (
            PARTITION BY detected_date ORDER BY driver_count DESC
          ) = 1
        )
        SELECT
          a.detected_date,
          a.observed_count,
          a.lower_bound,
          a.upper_bound,
          a.anomaly_probability,
          t.borough,
          t.complaint_type
        FROM anomalous_days a
        LEFT JOIN top_driver t USING (detected_date)
        ORDER BY a.anomaly_probability DESC
        """
        rows = [dict(r) for r in client.query(detect_sql).result()]

        # Empty can mean "no anomalies" — not a silent canned fallback.
        if not rows:
            return []

        anomalies = []
        for i, r in enumerate(rows):
            prob = float(r.get("anomaly_probability") or 0)
            if prob >= 0.98:
                severity = "high"
            elif prob >= 0.94:
                severity = "medium"
            else:
                severity = "low"

            observed = int(r.get("observed_count") or 0)
            upper = float(r.get("upper_bound") or observed)
            lower = float(r.get("lower_bound") or 0)
            expected = int((upper + lower) / 2)
            deviation = round((observed - expected) / max(expected, 1) * 100, 1)
            direction = "above" if deviation >= 0 else "below"

            anomalies.append({
                "id": f"anomaly_{i:03d}",
                "severity": severity,
                "borough": r.get("borough") or "Citywide",
                "complaint_type": r.get("complaint_type") or "All complaints",
                "detected_date": str(r.get("detected_date", "")),
                "observed_count": observed,
                "expected_count": expected,
                "deviation_pct": deviation,
                "label": (
                    f"Complaint volume anomaly on {r.get('detected_date')}"
                ),
                "description": (
                    f"Citywide volume was {abs(deviation)}% {direction} the expected range "
                    f"({observed:,} vs ~{expected:,} expected). "
                    f"Top driver: {r.get('complaint_type')} in {str(r.get('borough') or '').title()}. "
                    f"Anomaly probability: {prob:.0%}."
                ),
            })
        return anomalies

    except Exception as e:
        print(f"[ANOMALY ERROR] {e}")
        note_degraded(f"anomalies: {e}")
        return []


def _load_fallback() -> list[dict]:
    data = json.loads((FALLBACK_PATH / "anomalies.json").read_text())
    return data.get("anomalies", [])
