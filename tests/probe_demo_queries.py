"""Live probe: the four demo questions through the deterministic SQL path."""
import os
import sys
from pathlib import Path

os.environ["USE_FALLBACK"] = "false"
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.nl_to_sql import generate_sql
from core.bq_client import run_query

DEMOS = [
    "Which boroughs had the most complaints last month?",
    "Show daily noise complaint trends over the last 30 days",
    "What are the top 8 complaint types citywide?",
    "Map noise complaints across the city",
]

for q in DEMOS:
    sql = generate_sql(q)
    rows = run_query(sql)
    cols = list(rows[0].keys()) if rows else []
    print(f"{q[:50]:50s} -> {len(rows):4d} rows  cols={cols}")
    assert rows, f"NO ROWS for: {q}"

print("ALL DEMO QUERIES OK")
