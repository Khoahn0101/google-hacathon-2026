import os
import json
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

USE_FALLBACK = os.getenv("USE_FALLBACK", "false").lower() == "true"
FALLBACK_PATH = Path(__file__).parent.parent / "data" / "fallback"
BQ_DATASET = os.getenv("BQ_DATASET", "citymind")
GCP_PROJECT = os.getenv("GOOGLE_CLOUD_PROJECT", "")

# The public NY 311 dataset is frozen; its newest record is 2021-11-08.
DATA_END = "2021-11-08"


def get_forecast(horizon: int = 14, actual_days: int = 45) -> dict:
    """Return recent actual daily complaint volume plus an ML.FORECAST projection.

    Returns {"actuals": [{date, complaint_count}], "forecast": [{date, forecast, lower, upper}]}.
    """
    if USE_FALLBACK or not GCP_PROJECT:
        return _load_fallback()

    try:
        from google.cloud import bigquery

        client = bigquery.Client(project=GCP_PROJECT)
        model_ref = f"`{GCP_PROJECT}.{BQ_DATASET}.complaint_forecast`"

        actuals_sql = f"""
        SELECT DATE(created_date) AS date, COUNT(*) AS complaint_count
        FROM `bigquery-public-data.new_york_311.311_service_requests`
        WHERE DATE(created_date) >= DATE_SUB(DATE '{DATA_END}', INTERVAL {actual_days} DAY)
          AND DATE(created_date) < DATE '{DATA_END}'
        GROUP BY date
        ORDER BY date
        """

        forecast_sql = f"""
        SELECT
          DATE(forecast_timestamp) AS date,
          forecast_value,
          prediction_interval_lower_bound AS lower,
          prediction_interval_upper_bound AS upper
        FROM ML.FORECAST(MODEL {model_ref},
                         STRUCT({horizon} AS horizon, 0.9 AS confidence_level))
        ORDER BY date
        """

        actuals = [
            {"date": str(r["date"]), "complaint_count": int(r["complaint_count"])}
            for r in client.query(actuals_sql).result()
        ]
        forecast = [
            {
                "date": str(r["date"]),
                "forecast": round(float(r["forecast_value"]), 1),
                "lower": max(0.0, round(float(r["lower"]), 1)),
                "upper": round(float(r["upper"]), 1),
            }
            for r in client.query(forecast_sql).result()
        ]

        if not actuals or not forecast:
            return _load_fallback()
        return {"actuals": actuals, "forecast": forecast}

    except Exception as e:
        print(f"[FORECAST ERROR] {e}")
        return _load_fallback()


def _load_fallback() -> dict:
    return json.loads((FALLBACK_PATH / "forecast.json").read_text())
