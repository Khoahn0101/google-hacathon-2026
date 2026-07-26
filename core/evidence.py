"""Build a downloadable evidence pack (ZIP) for agency meetings."""
from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import datetime, timezone


def build_evidence_pack(case: dict, playbook: dict | None = None) -> bytes:
    """Return ZIP bytes: case.md, outcome.json, drills/*.csv."""
    buf = io.BytesIO()
    anomaly = case.get("anomaly") or {}
    playbook = playbook or {}
    outcome = case.get("outcome") or {}

    md_lines = [
        f"# CityMind Evidence Pack — {case.get('id', '')}",
        "",
        f"Generated: {datetime.now(timezone.utc).isoformat()}",
        f"Status: {case.get('status', '')}",
        f"Playbook: {playbook.get('title', case.get('playbook_id', ''))}",
        f"Owner: {playbook.get('owner_agency', '')}",
        "",
        "## Anomaly",
        f"- Type: {anomaly.get('complaint_type')}",
        f"- Borough: {anomaly.get('borough')}",
        f"- Detected: {anomaly.get('detected_date')}",
        f"- Observed: {anomaly.get('observed_count')} vs expected ~{anomaly.get('expected_count')}",
        f"- Deviation: {anomaly.get('deviation_pct')}%",
        "",
        "## Notes",
        case.get("notes") or "(none)",
        "",
        "## Interventions",
    ]
    for i, iv in enumerate(case.get("interventions") or [], 1):
        md_lines.append(f"{i}. {iv.get('at', '')} by {iv.get('by', '')}")
    if not case.get("interventions"):
        md_lines.append("(none)")

    md_lines += [
        "",
        "## Outcome",
        f"- Verdict: {outcome.get('verdict', 'n/a')}",
        f"- Confidence: {outcome.get('confidence', 'n/a')}",
        f"- Detail: {outcome.get('detail', '')}",
        "",
        "## Playbook steps",
    ]
    for s in playbook.get("steps") or []:
        md_lines.append(f"- [{s.get('action', '').upper()}] {s.get('text', '')}")

    esc = playbook.get("escalation") or {}
    if esc:
        md_lines += ["", f"## Escalation (next owner: {esc.get('next_owner', '')})"]
        for s in esc.get("steps") or []:
            md_lines.append(f"- [{s.get('action', '').upper()}] {s.get('text', '')}")

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("case.md", "\n".join(md_lines) + "\n")
        zf.writestr(
            "outcome.json",
            json.dumps(outcome, indent=2, default=str),
        )
        zf.writestr(
            "case_meta.json",
            json.dumps(
                {
                    "id": case.get("id"),
                    "status": case.get("status"),
                    "interventions": case.get("interventions"),
                    "anomaly": anomaly,
                },
                indent=2,
                default=str,
            ),
        )
        drills = case.get("drills") or {}
        for name, rows in drills.items():
            if not isinstance(rows, list) or not rows:
                continue
            csv_buf = io.StringIO()
            writer = csv.DictWriter(csv_buf, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
            zf.writestr(f"drills/{name}.csv", csv_buf.getvalue())

    return buf.getvalue()
