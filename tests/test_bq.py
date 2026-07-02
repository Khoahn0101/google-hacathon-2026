"""Diagnostic: verify BigQuery access and data freshness on the NY 311 public dataset."""
import os
from dotenv import load_dotenv

load_dotenv()

from google.cloud import bigquery

project = os.getenv("GOOGLE_CLOUD_PROJECT")
print(f"Project: {project}")
client = bigquery.Client(project=project)

# 1. Basic access + freshness check
sql_freshness = """
SELECT MIN(created_date) AS oldest, MAX(created_date) AS newest, COUNT(*) AS total
FROM `bigquery-public-data.new_york_311.311_service_requests`
"""
rows = list(client.query(sql_freshness).result())
r = rows[0]
print(f"Access OK. Total rows: {r['total']:,}")
print(f"Data range: {r['oldest']} -> {r['newest']}")

# 2. The exact pattern the app uses (last 30 days relative to now)
sql_recent = """
SELECT borough, COUNT(*) AS cnt
FROM `bigquery-public-data.new_york_311.311_service_requests`
WHERE created_date >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY)
GROUP BY borough ORDER BY cnt DESC
"""
rows = list(client.query(sql_recent).result())
print(f"\nLast-30-days query returned {len(rows)} rows:")
for row in rows:
    print(f"  {row['borough']}: {row['cnt']:,}")
