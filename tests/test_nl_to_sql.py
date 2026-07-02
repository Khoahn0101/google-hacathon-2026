"""Diagnostic: NL-to-SQL generation + execution for the 3 demo questions."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.nl_to_sql import generate_sql
from core.bq_client import run_query

QUESTIONS = [
    "Which boroughs had the most complaints last month?",
    "Show daily noise complaint trends over the last 30 days",
    "What are the top 8 complaint types citywide?",
]

for q in QUESTIONS:
    print("=" * 70)
    print(f"Q: {q}")
    sql = generate_sql(q)
    print(f"SQL:\n{sql}")
    rows = run_query(sql)
    print(f"-> {len(rows)} rows")
    for row in rows[:3]:
        print(f"   {row}")
