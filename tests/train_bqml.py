"""One-shot: create the citymind dataset and train the ARIMA_PLUS forecast model."""
import os
from dotenv import load_dotenv

load_dotenv()

from google.cloud import bigquery

project = os.getenv("GOOGLE_CLOUD_PROJECT")
dataset_id = os.getenv("BQ_DATASET", "citymind")
client = bigquery.Client(project=project)

ds_ref = bigquery.Dataset(f"{project}.{dataset_id}")
ds_ref.location = "US"  # public dataset lives in US multi-region
client.create_dataset(ds_ref, exists_ok=True)
print(f"Dataset {project}.{dataset_id} ready")

train_sql = f"""
CREATE OR REPLACE MODEL `{project}.{dataset_id}.complaint_forecast`
OPTIONS(
  model_type='ARIMA_PLUS',
  time_series_timestamp_col='date',
  time_series_data_col='complaint_count'
)
AS
SELECT
  DATE(created_date) AS date,
  COUNT(*) AS complaint_count
FROM `bigquery-public-data.new_york_311.311_service_requests`
-- exclude the dataset's partial final day (cuts off ~2 AM); it would skew the forecast low
WHERE DATE(created_date) < DATE '2021-11-08'
GROUP BY date
ORDER BY date
"""
print("Starting BQML training (this takes 15-30 min)...")
job = client.query(train_sql)
job.result()
print(f"Model trained: {project}.{dataset_id}.complaint_forecast")
