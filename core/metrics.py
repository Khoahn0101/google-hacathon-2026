"""Monitored-metric primitive shared by watchlists and outcome checks.

Design contract (enables later Cloud Scheduler migration):
  - evaluate_metric(rule) is PURE apart from read-only BigQuery: no Streamlit
    state, no side effects. A scheduler can call it on a timer unchanged.
  - persist_metric_result / load_latest_results handle storage separately.

Rule shape:
  {
    "id": str,
    "kind": "watchlist" | "outcome",
    "borough": str | None,          # None/"" = citywide
    "complaint_type": str | None,   # None/"" = all complaints
    "window_days": int,             # comparison window length
    "threshold_pct": float,         # watchlist fire threshold
    "case_id": str | None,          # outcome rules link back to a case
    "anchor_date": str | None,      # outcome: action anchor (YYYY-MM-DD)
    "created_at": str,
  }
"""
import os
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from .data_mode import note_degraded, use_fallback

FALLBACK_PATH = Path(__file__).parent.parent / "data" / "fallback"
GCP_PROJECT = os.getenv("GOOGLE_CLOUD_PROJECT", "")
# Back-compat for tests that read USE_FALLBACK from this module.
USE_FALLBACK = use_fallback()

# The public NY 311 dataset is frozen; evaluation windows anchor to its end.
DATA_END = date(2021, 11, 8)

# A treatment delta must beat both baselines by this many percentage points
# before we call the outcome "improved" (controls regression to the mean).
IMPROVEMENT_MARGIN_PTS = 5.0

# Below this before-window count, verdict is insufficient_data (thin sample).
MIN_BASELINE_COUNT = 5

TABLE = "`bigquery-public-data.new_york_311.311_service_requests`"

RULES_COLLECTION = "watchlist_rules"
RESULTS_COLLECTION = "metric_results"


# ── Data access ───────────────────────────────────────────────────────────────

def _fetch_daily_counts(borough: str | None, complaint_type: str | None,
                        start: date, end: date) -> dict[str, int]:
    """Daily complaint counts for a segment. Returns {iso_date: count}."""
    if use_fallback():
        return _fallback_counts(borough, complaint_type)

    if not GCP_PROJECT:
        note_degraded("metrics: GOOGLE_CLOUD_PROJECT not set")
        raise RuntimeError("GOOGLE_CLOUD_PROJECT not set; cannot fetch live counts")

    from google.cloud import bigquery

    try:
        client = bigquery.Client(project=GCP_PROJECT)
        filters, params = "", []
        if borough and borough.lower() not in ("citywide", ""):
            filters += " AND UPPER(borough) = @borough"
            params.append(bigquery.ScalarQueryParameter("borough", "STRING", borough.upper()))
        if complaint_type and complaint_type.lower() not in ("all complaints", ""):
            filters += " AND complaint_type = @complaint_type"
            params.append(bigquery.ScalarQueryParameter("complaint_type", "STRING", complaint_type))
        params += [
            bigquery.ScalarQueryParameter("start_date", "DATE", start.isoformat()),
            bigquery.ScalarQueryParameter("end_date", "DATE", end.isoformat()),
        ]

        sql = f"""
        SELECT DATE(created_date) AS date, COUNT(*) AS cnt
        FROM {TABLE}
        WHERE DATE(created_date) BETWEEN @start_date AND @end_date {filters}
        GROUP BY date
        """
        job = client.query(sql, job_config=bigquery.QueryJobConfig(
            query_parameters=params, maximum_bytes_billed=5_000_000_000))
        return {str(r["date"]): int(r["cnt"]) for r in job.result()}
    except Exception as e:
        note_degraded(f"metrics: {e}")
        raise


def _window_sum(counts: dict[str, int], start: date, end: date) -> int:
    total, d = 0, start
    while d <= end:
        total += counts.get(d.isoformat(), 0)
        d += timedelta(days=1)
    return total


def _delta_pct(observed: float, baseline: float) -> float:
    return round((observed - baseline) / max(baseline, 1) * 100, 1)


# ── Pure evaluation ───────────────────────────────────────────────────────────

def evaluate_metric(rule: dict) -> dict:
    """Evaluate one rule. Read-only; caller persists the result."""
    kind = rule.get("kind", "watchlist")
    if kind == "outcome":
        return _evaluate_outcome(rule)
    return _evaluate_watchlist(rule)


def _evaluate_watchlist(rule: dict) -> dict:
    window = int(rule.get("window_days", 7))
    threshold = float(rule.get("threshold_pct", 20))

    # Current window ends at DATA_END; baseline is the window before it.
    cur_end = DATA_END - timedelta(days=1)
    cur_start = cur_end - timedelta(days=window - 1)
    base_end = cur_start - timedelta(days=1)
    base_start = base_end - timedelta(days=window - 1)

    counts = _fetch_daily_counts(rule.get("borough"), rule.get("complaint_type"),
                                 base_start, cur_end)
    observed = _window_sum(counts, cur_start, cur_end)
    baseline = _window_sum(counts, base_start, base_end)
    delta = _delta_pct(observed, baseline)

    return {
        "rule_id": rule.get("id"),
        "kind": "watchlist",
        "observed": observed,
        "baseline": baseline,
        "delta_pct": delta,
        "fired": delta >= threshold,
        "verdict": "fired" if delta >= threshold else "ok",
        "detail": (
            f"{observed:,} complaints in the last {window} days vs "
            f"{baseline:,} in the prior window ({delta:+.1f}%)."
        ),
        "computed_at": datetime.now(timezone.utc).isoformat(),
    }


def _evaluate_outcome(rule: dict) -> dict:
    """Seasonality-aware outcome: treatment delta must beat the same-weekday
    prior-month delta AND the citywide delta by IMPROVEMENT_MARGIN_PTS."""
    window = int(rule.get("window_days", 7))
    anchor = date.fromisoformat(str(rule["anchor_date"])[:10])

    before_start = anchor - timedelta(days=window)
    before_end = anchor - timedelta(days=1)
    after_start = anchor + timedelta(days=1)
    after_end = anchor + timedelta(days=window)

    # Same weekday pattern ~4 weeks earlier controls weekly seasonality.
    shift = timedelta(days=28)

    segment = _fetch_daily_counts(
        rule.get("borough"), rule.get("complaint_type"),
        before_start - shift, after_end)
    citywide = _fetch_daily_counts(None, None, before_start, after_end)

    seg_before = _window_sum(segment, before_start, before_end)
    seg_after = _window_sum(segment, after_start, after_end)
    seas_before = _window_sum(segment, before_start - shift, before_end - shift)
    seas_after = _window_sum(segment, after_start - shift, after_end - shift)
    city_before = _window_sum(citywide, before_start, before_end)
    city_after = _window_sum(citywide, after_start, after_end)

    treatment = _delta_pct(seg_after, seg_before)
    seasonal = _delta_pct(seas_after, seas_before)
    citywide_delta = _delta_pct(city_after, city_before)

    thin = seg_before < MIN_BASELINE_COUNT
    if (seg_before == 0 and seg_after == 0) or thin:
        verdict = "insufficient_data"
    elif (treatment < seasonal - IMPROVEMENT_MARGIN_PTS
          and treatment < citywide_delta - IMPROVEMENT_MARGIN_PTS):
        verdict = "improved"
    else:
        verdict = "no_improvement"

    confidence = (
        "low" if verdict == "insufficient_data" or thin
        else "medium" if seg_before < 50
        else "high"
    )
    detail_map = {
        "improved": "Improvement beats both baselines — action likely effective.",
        "no_improvement": "Change does not beat baselines — consider escalation.",
        "insufficient_data": (
            "Not enough data in the segment windows "
            f"(before-window count={seg_before}, need ≥{MIN_BASELINE_COUNT}). "
            "Do not treat this as success or failure yet."
        ),
    }

    return {
        "rule_id": rule.get("id"),
        "kind": "outcome",
        "case_id": rule.get("case_id"),
        "observed": seg_after,
        "baseline": seg_before,
        "delta_pct": treatment,
        "seasonal_delta_pct": seasonal,
        "citywide_delta_pct": citywide_delta,
        "fired": verdict != "improved",
        "verdict": verdict,
        "confidence": confidence,
        "detail": (
            f"Segment volume changed {treatment:+.1f}% in the {window} days after action "
            f"(seasonal baseline {seasonal:+.1f}%, citywide {citywide_delta:+.1f}%). "
            + detail_map[verdict]
        ),
        "computed_at": datetime.now(timezone.utc).isoformat(),
    }


# ── Persistence (kept separate from evaluation on purpose) ────────────────────

def persist_metric_result(rule_id: str, result: dict) -> None:
    from .firestore_client import set_doc
    set_doc(RESULTS_COLLECTION, rule_id, result)


def load_latest_results() -> list[dict]:
    from .firestore_client import list_docs
    return list_docs(RESULTS_COLLECTION)


def save_rule(rule: dict) -> None:
    from .firestore_client import set_doc
    set_doc(RULES_COLLECTION, rule["id"], rule)


def list_rules() -> list[dict]:
    from .firestore_client import list_docs
    return list_docs(RULES_COLLECTION)


def delete_rule(rule_id: str) -> None:
    from .firestore_client import delete_doc, get_doc
    delete_doc(RULES_COLLECTION, rule_id)
    if get_doc(RESULTS_COLLECTION, rule_id):
        delete_doc(RESULTS_COLLECTION, rule_id)


def evaluate_all_rules() -> list[dict]:
    """Evaluate every stored rule and persist results. Called on page load now;
    a Cloud Scheduler job can call this same function later."""
    results = []
    for rule in list_rules():
        try:
            result = evaluate_metric(rule)
            persist_metric_result(rule["id"], result)
            results.append(result)
        except Exception as e:
            print(f"[METRIC ERROR] rule {rule.get('id')}: {e}")
    return results


def run_evaluation_cycle() -> dict:
    """Full cycle: evaluate rules, persist results, and drive case transitions
    from outcome verdicts. Lives outside Streamlit on purpose — page load calls
    it today, Cloud Scheduler can call it unchanged later.

    Outcome rules whose case is no longer in `monitoring` are skipped: the
    verdict is already settled on the case, so re-querying BQ for them on every
    page load would be wasted work."""
    from .cases import get_case, save_case_fields, transition

    results = []
    transitions = []
    for rule in list_rules():
        try:
            case = None
            if rule.get("kind") == "outcome":
                case = get_case(rule.get("case_id") or "")
                if not case or case.get("status") != "monitoring":
                    continue

            result = evaluate_metric(rule)
            persist_metric_result(rule["id"], result)
            results.append(result)

            if case is None:
                continue
            save_case_fields(case["id"], {"outcome": result})
            if result["verdict"] == "improved":
                transition(case["id"], "closed")
                transitions.append({"case_id": case["id"], "to": "closed"})
            elif result["verdict"] == "no_improvement":
                transition(case["id"], "escalated")
                transitions.append({"case_id": case["id"], "to": "escalated"})
            # insufficient_data: stay in monitoring
        except Exception as e:
            print(f"[METRIC ERROR] rule {rule.get('id')}: {e}")
    return {"results": results, "transitions": transitions}


def make_watchlist_rule(borough: str | None, complaint_type: str | None,
                        threshold_pct: float = 20, window_days: int = 7) -> dict:
    seg = f"{borough or 'citywide'}_{complaint_type or 'all'}".lower().replace(" ", "_")
    return {
        "id": f"watch_{seg}",
        "kind": "watchlist",
        "borough": borough,
        "complaint_type": complaint_type,
        "window_days": window_days,
        "threshold_pct": threshold_pct,
        "case_id": None,
        "anchor_date": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


# Days between anomaly detection and the operational response taking effect.
# The outcome anchor is detection + this lag: the before-window then covers the
# spike itself and the after-window measures the post-response period.
RESPONSE_LAG_DAYS = 2

# Re-action after escalate shifts the synthetic anchor forward by one window
# so the after-period measures a new intervention (frozen dataset has no
# wall-clock "today" that overlaps 311 data).
REACTION_SHIFT_DAYS = 7


def intervention_anchor_date(case: dict) -> date:
    """Latest intervention anchor on the frozen timeline.

    1st action: detected + RESPONSE_LAG_DAYS
    nth re-action: prior + REACTION_SHIFT_DAYS per extra intervention
    """
    anomaly = case.get("anomaly", {})
    detected = date.fromisoformat(str(anomaly.get("detected_date", ""))[:10])
    n = max(len(case.get("interventions") or []), 1)
    return detected + timedelta(
        days=RESPONSE_LAG_DAYS + (n - 1) * REACTION_SHIFT_DAYS
    )


def make_outcome_rule(case: dict, window_days: int = 7) -> dict:
    """Outcome rule anchored to the latest intervention (detection + lag +
    re-action shifts). On the frozen dataset the after-window already exists."""
    anomaly = case.get("anomaly", {})
    borough = anomaly.get("borough")
    ctype = anomaly.get("complaint_type")
    anchor = intervention_anchor_date(case)
    return {
        "id": f"outcome_{case['id']}",
        "kind": "outcome",
        "borough": None if (borough or "").lower() == "citywide" else borough,
        "complaint_type": None if (ctype or "").lower() == "all complaints" else ctype,
        "window_days": window_days,
        "threshold_pct": 0,
        "case_id": case["id"],
        "anchor_date": anchor.isoformat(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def suggest_watchlist_threshold(borough: str | None, complaint_type: str | None,
                                window_days: int = 30) -> float:
    """Suggest a fire threshold from recent day-over-day volatility (1.5× stdev),
    clamped to [10, 50]. Falls back to 20 when data is thin."""
    end = DATA_END - timedelta(days=1)
    start = end - timedelta(days=window_days - 1)
    counts = _fetch_daily_counts(borough, complaint_type, start, end)
    vals = []
    d = start + timedelta(days=1)
    while d <= end:
        prev = counts.get((d - timedelta(days=1)).isoformat(), 0)
        cur = counts.get(d.isoformat(), 0)
        if prev > 0:
            vals.append((cur - prev) / prev * 100)
        d += timedelta(days=1)
    if len(vals) < 5:
        return 20.0
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / len(vals)
    stdev = var ** 0.5
    suggested = round(max(10.0, min(50.0, 1.5 * stdev)), 1)
    return suggested if suggested >= 10 else 20.0


def get_outcome_series(rule: dict) -> dict:
    """Daily segment counts around the outcome windows, for charting.

    Returns {"points": [{date, count}], "anchor": str,
             "before": [start, end], "after": [start, end]}.
    """
    window = int(rule.get("window_days", 7))
    anchor = date.fromisoformat(str(rule["anchor_date"])[:10])
    start = anchor - timedelta(days=window + 3)
    end = anchor + timedelta(days=window + 3)
    counts = _fetch_daily_counts(rule.get("borough"), rule.get("complaint_type"),
                                 start, end)
    points = []
    d = start
    while d <= end:
        iso = d.isoformat()
        if iso in counts:
            points.append({"date": iso, "count": counts[iso]})
        d += timedelta(days=1)
    return {
        "points": points,
        "anchor": anchor.isoformat(),
        "before": [(anchor - timedelta(days=window)).isoformat(),
                   (anchor - timedelta(days=1)).isoformat()],
        "after": [(anchor + timedelta(days=1)).isoformat(),
                  (anchor + timedelta(days=window)).isoformat()],
    }


def _fallback_counts(borough, complaint_type) -> dict[str, int]:
    path = FALLBACK_PATH / "daily_counts.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        key = "citywide" if not borough else "segment"
        return data.get(key, {})
    return {}
