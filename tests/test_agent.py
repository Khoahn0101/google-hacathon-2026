"""Diagnostic: full ADK agent chat flow (the path behind the Send button)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.agent import ask_agent

for q in [
    "Which boroughs had the most complaints last month?",
    "What about just noise complaints?",
    "Map noise complaints across the city",
]:
    print("=" * 70)
    print(f"Q: {q}")
    answer = ask_agent(q)
    print(f"A: {answer}")

print("AGENT OK")
