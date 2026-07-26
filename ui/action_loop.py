"""Action-loop orchestration helpers used by the Streamlit UI."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ui.helpers import load_outcome_series, clear_data_caches


def investigate_anomaly(anomaly: dict) -> dict:
    from core.cases import upsert_case, transition, save_case_fields
    from core.investigate import run_drills
    from core.playbook import match_playbook

    case = upsert_case(anomaly)
    if case.get("status") == "open":
        case = transition(case["id"], "investigating")
    if not case.get("drills"):
        drills = run_drills(anomaly)
        playbook = match_playbook(anomaly.get("complaint_type", ""))
        save_case_fields(case["id"], {"drills": drills,
                                      "playbook_id": playbook.get("id")})
        case = case | {"drills": drills, "playbook_id": playbook.get("id")}
    return case


def _fetch_chart_backup(question: str) -> dict | None:
    q = question.lower()
    is_map = any(w in q for w in ("map", "where", "location", "plot", "across the city"))
    is_data = is_map or any(w in q for w in (
        "show", "which", "what", "top", "trend", "daily", "how many", "most", "borough",
    ))
    if not is_data:
        return None
    try:
        from core.nl_to_sql import generate_sql
        from core.bq_client import run_query
        from core.sql_audit import log_sql_audit
        from core.sql_guard import SqlGuardError

        sql = generate_sql(question)
        try:
            rows = run_query(sql)
            sql = run_query.last_sql or sql
            log_sql_audit(
                question=question, sql=sql, row_count=len(rows),
                bytes_billed=run_query.last_bytes_billed, ok=True, source="demo_bypass",
            )
        except SqlGuardError as e:
            log_sql_audit(question=question, sql=sql, ok=False, error=str(e),
                          source="demo_bypass")
            return None
        if rows:
            return {"rows": rows, "question": question, "sql": sql}
    except Exception as e:
        print(f"[CHART BACKUP] {e}")
    return None


def mark_case_actioned(case: dict) -> None:
    """Record an intervention, move to monitoring, create/update outcome rule."""
    from core.cases import transition, get_case, ACTOR
    from core.metrics import make_outcome_rule, save_rule

    now = datetime.now(timezone.utc).isoformat()
    interventions = list(case.get("interventions") or [])
    interventions.append({"at": now, "by": ACTOR})
    transition(case["id"], "actioned", extra={
        "intervention_at": now,
        "interventions": interventions,
        "outcome": None,
    })
    case = transition(case["id"], "monitoring")
    case = get_case(case["id"]) or case
    save_rule(make_outcome_rule(case))
    load_outcome_series.clear()


def run_page_load_evaluation(force: bool = False) -> None:
    if st.session_state.metrics_evaluated and not force:
        return
    try:
        from core.metrics import run_evaluation_cycle
        cycle = run_evaluation_cycle()
        st.session_state.metric_results = cycle["results"]
        st.session_state.outcome_transitions = cycle["transitions"]
    except Exception as e:
        print(f"[PAGE LOAD EVAL ERROR] {e}")
        st.session_state.metric_results = []
    st.session_state.metrics_evaluated = True


def reset_demo_data() -> None:
    from core.firestore_client import clear_collection

    for collection in ("cases", "watchlist_rules", "metric_results", "outbox", "sql_audit"):
        clear_collection(collection)
    st.session_state.focus_case_id = None
    st.session_state.metric_results = []
    st.session_state.outcome_transitions = []
    st.session_state.metrics_evaluated = True
    clear_data_caches()


def render_outcome_chart(case: dict, *, expanded: bool = True) -> None:
    try:
        from core.metrics import make_outcome_rule
        rule = make_outcome_rule(case)
        series = load_outcome_series(case["id"], rule)
    except Exception as e:
        st.caption(f"Outcome chart unavailable: {e}")
        return
    points = series.get("points") or []
    if not points:
        st.caption("No volume data around the action window.")
        return

    with st.expander("Before / after volume evidence", expanded=expanded):
        df = pd.DataFrame(points)
        verdict = (case.get("outcome") or {}).get("verdict", "")
        after_color = ("rgba(63,185,80,0.15)" if verdict == "improved"
                       else "rgba(248,81,73,0.12)")

        fig = go.Figure()
        fig.add_vrect(x0=series["before"][0], x1=series["before"][1],
                      fillcolor="rgba(139,148,158,0.12)", line_width=0,
                      annotation_text="before", annotation_font_color="#8b949e",
                      annotation_position="top left")
        fig.add_vrect(x0=series["after"][0], x1=series["after"][1],
                      fillcolor=after_color, line_width=0,
                      annotation_text="after action", annotation_font_color="#8b949e",
                      annotation_position="top right")
        fig.add_vline(x=series["anchor"], line_dash="dash", line_color="#d29922")
        fig.add_trace(go.Scatter(
            x=df["date"], y=df["count"], mode="lines+markers",
            line=dict(color="#58a6ff", width=2), marker=dict(size=5),
            name="Daily volume",
        ))
        fig.update_layout(
            plot_bgcolor="#0d1117", paper_bgcolor="#0d1117", font_color="#e6edf3",
            margin=dict(l=10, r=10, t=26, b=10), height=240, showlegend=False,
            xaxis=dict(gridcolor="#21262d"),
            yaxis=dict(gridcolor="#21262d", title="Complaints/day"),
        )
        st.plotly_chart(fig, use_container_width=True)
        st.caption(
            f"Dashed line = response anchor ({series['anchor']}). "
            "Verdict compares shaded windows against seasonal and citywide baselines."
        )
