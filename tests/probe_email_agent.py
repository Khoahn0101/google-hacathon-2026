"""Live probe: Gemini drafts a handoff email for the top real anomaly."""
import os
import sys
from pathlib import Path

os.environ["USE_FALLBACK"] = "false"
sys.path.insert(0, str(Path(__file__).parent.parent))

from core.anomaly import get_anomalies
from core.investigate import run_drills
from core.playbook import match_playbook
from core.email_agent import draft_email

anomaly = get_anomalies()[0]
case = {"id": "probe", "anomaly": anomaly, "drills": run_drills(anomaly),
        "notes": "Route audit requested for district BK-12."}
playbook = match_playbook(anomaly.get("complaint_type", ""))

email = draft_email(case, playbook)
print("drafted_by:", email["drafted_by"])
print("to:        ", email["to"], f"({email['to_role']})")
print("subject:   ", email["subject"])
print("-" * 60)
print(email["body"])
assert email["drafted_by"] == "gemini", "Gemini draft did not succeed"
print("\nEMAIL AGENT OK")
