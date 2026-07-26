"""One-off generator for action-loop fallback data (drills + daily counts).

Creates:
  data/fallback/drills.json        canned drill-down results
  data/fallback/daily_counts.json  synthetic daily volumes so the fallback
                                   outcome check demonstrates an "improved"
                                   verdict (segment drops post-action while
                                   citywide stays flat).
"""
import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).parent.parent / "data" / "fallback"
random.seed(42)


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def series(start: date, end: date, base: int, weekly_amp: float,
           drop_after: date | None = None, drop_factor: float = 1.0) -> dict:
    out = {}
    for d in daterange(start, end):
        # Weekly seasonality: weekdays busier than weekends.
        seasonal = 1 + weekly_amp * math.cos((d.weekday() / 7) * 2 * math.pi)
        val = base * seasonal * random.uniform(0.92, 1.08)
        if drop_after and d > drop_after:
            val *= drop_factor
        out[d.isoformat()] = int(val)
    return out


def main():
    # Segment (e.g. Brooklyn noise): spikes before the 2026-07-01 anomaly,
    # then improves after action. Also covers the frozen-data watchlist window.
    segment = {}
    segment.update(series(date(2021, 9, 15), date(2021, 11, 8), 620, 0.15))
    segment.update(series(date(2026, 5, 20), date(2026, 7, 15), 980, 0.15,
                          drop_after=date(2026, 7, 1), drop_factor=0.68))

    citywide = {}
    citywide.update(series(date(2021, 9, 15), date(2021, 11, 8), 7800, 0.12))
    citywide.update(series(date(2026, 5, 20), date(2026, 7, 15), 8100, 0.12))

    (OUT / "daily_counts.json").write_text(
        json.dumps({"segment": segment, "citywide": citywide}, indent=1),
        encoding="utf-8")

    drills = {
        "top_zips": [
            {"incident_zip": "11211", "complaint_count": 412},
            {"incident_zip": "11206", "complaint_count": 388},
            {"incident_zip": "11237", "complaint_count": 341},
            {"incident_zip": "11221", "complaint_count": 296},
            {"incident_zip": "11216", "complaint_count": 254},
            {"incident_zip": "11207", "complaint_count": 231},
            {"incident_zip": "11233", "complaint_count": 198},
            {"incident_zip": "11238", "complaint_count": 176},
        ],
        "hour_of_day": [
            {"hour": h, "complaint_count": c} for h, c in enumerate([
                310, 285, 190, 95, 60, 45, 55, 80, 120, 140, 155, 170,
                185, 175, 165, 180, 210, 250, 300, 380, 470, 560, 610, 420])
        ],
        "agencies": [
            {"agency_name": "New York City Police Department", "complaint_count": 3120},
            {"agency_name": "Department of Environmental Protection", "complaint_count": 640},
            {"agency_name": "Department of Buildings", "complaint_count": 180},
        ],
        "peer_days": [
            {"date": (date(2026, 7, 1) + timedelta(days=off)).isoformat(),
             "complaint_count": int(4400 * (1.6 if off == 0 else random.uniform(0.9, 1.15)))}
            for off in range(-14, 15)
        ],
    }
    (OUT / "drills.json").write_text(json.dumps(drills, indent=1), encoding="utf-8")
    print("Wrote", OUT / "daily_counts.json", "and", OUT / "drills.json")


if __name__ == "__main__":
    main()
