"""Shared Streamlit session helpers and cached loaders."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import streamlit as st

from core.data_mode import note_degraded, use_fallback

FALLBACK_PATH = Path(__file__).parent.parent / "data" / "fallback"
USE_FALLBACK = use_fallback()

STATUS_COLORS = {
    "open": "#8b949e", "investigating": "#58a6ff", "actioned": "#d29922",
    "monitoring": "#a371f7", "closed": "#3fb950", "escalated": "#f85149",
    "reopened": "#d29922",
}


def init_session_state() -> None:
    defaults = [
        ("messages", []),
        ("chart_data", None),
        ("brief_text", None),
        ("anomalies", []),
        ("kpis", {}),
        ("suggestions", []),
        ("metric_results", []),
        ("outcome_transitions", []),
        ("metrics_evaluated", False),
        ("focus_case_id", None),
    ]
    for key, default in defaults:
        if key not in st.session_state:
            st.session_state[key] = default
    if "agent_user_id" not in st.session_state:
        st.session_state.agent_user_id = str(uuid.uuid4())


@st.cache_resource(show_spinner=False)
def load_agent():
    from core.agent import ask_agent
    return ask_agent


@st.cache_resource(show_spinner=False)
def load_anomaly_fetcher():
    from core.anomaly import get_anomalies
    return get_anomalies


@st.cache_resource(show_spinner=False)
def load_kpi_fetcher():
    from core.bq_client import get_kpis
    return get_kpis


@st.cache_resource(show_spinner=False)
def load_brief_generator():
    from core.brief import generate_brief
    return generate_brief


@st.cache_resource(show_spinner=False)
def load_suggester():
    from core.suggest import suggest_followups
    return suggest_followups


@st.cache_data(show_spinner=False, ttl=7200)
def load_forecast() -> dict:
    from core.forecast import get_forecast
    if use_fallback():
        return get_forecast()
    try:
        return get_forecast()
    except Exception as e:
        note_degraded(f"forecast: {e}")
        return {"actuals": [], "forecast": []}


@st.cache_data(show_spinner=False, ttl=7200)
def cached_kpis() -> dict:
    if use_fallback():
        return get_fallback_kpis()
    try:
        return load_kpi_fetcher()()
    except Exception as e:
        note_degraded(f"kpis: {e}")
        return {}


@st.cache_data(show_spinner=False, ttl=7200)
def cached_anomalies() -> list:
    if use_fallback():
        return get_fallback_anomalies()
    try:
        return load_anomaly_fetcher()()
    except Exception as e:
        note_degraded(f"anomalies: {e}")
        return []


def clear_data_caches() -> None:
    cached_kpis.clear()
    cached_anomalies.clear()
    load_forecast.clear()
    load_outcome_series.clear()


@st.cache_data(show_spinner=False, ttl=3600)
def load_outcome_series(case_id: str, _rule: dict) -> dict:
    from core.metrics import get_outcome_series
    return get_outcome_series(_rule)


def get_fallback_kpis() -> dict:
    return json.loads((FALLBACK_PATH / "query_result.json").read_text()).get("kpis", {})


def get_fallback_anomalies() -> list:
    return json.loads((FALLBACK_PATH / "anomalies.json").read_text()).get("anomalies", [])


def get_fallback_flow(question: str) -> dict:
    flows = json.loads((FALLBACK_PATH / "query_result.json").read_text())["demo_flows"]
    q = question.lower()
    if any(w in q for w in ("map", "plot", "locat", "where", "across the city")):
        return flows["map_noise"]
    if any(w in q for w in ("trend", "daily", "over the last")) and "map" not in q:
        return flows["daily_trend"]
    if any(w in q for w in ("type", "types", "kind", "category")):
        return flows["top_complaint_types"]
    if "noise" in q:
        return flows["daily_trend"]
    return flows["neighborhoods_most_complaints"]


def fallback_answer(question: str, flow: dict) -> str:
    if flow.get("chart_type") == "map" or "latitude" in (flow.get("columns") or []):
        return (
            f"I've plotted **noise complaint** incident locations across NYC — "
            f"see the map in the visualization panel ({len(flow['rows'])} points)."
        )
    top = flow["rows"][0]
    keys = list(top.keys())
    return (
        f"Based on the latest NYC 311 data, **{top[keys[0]]}** leads with "
        f"**{top[keys[1]]:,}** records. See the chart for the full breakdown "
        f"({len(flow['rows'])} rows returned)."
    )


def fallback_brief(kpis: dict, anomalies: list) -> str:
    alerts = "\n".join(
        f"- **[{a['severity'].upper()}]** {a['label']}: {a['description']}" for a in anomalies
    )
    return (
        "# CityMind Executive Decision Brief\n\n"
        "## Situation Summary\n"
        f"The city logged **{kpis.get('total_complaints_30d', 0):,} complaints** in the last 30 days, "
        f"with **{kpis.get('open_cases', 0):,} still open** and an average resolution time of "
        f"**{kpis.get('avg_resolution_hours', 0)} hours**. {kpis.get('most_active_borough', 'N/A').title()} "
        "is the highest-volume borough this period.\n\n"
        "## Active Alerts\n" + (alerts or "None detected.") + "\n\n"
        "## Recommended Actions\n"
        "1. Deploy targeted noise enforcement to Brooklyn during evening peak hours.\n"
        "2. Audit heating infrastructure in Bronx ZIP codes 10451-10456 before winter demand rises.\n"
        "3. Review parking enforcement coverage near Jamaica and Flushing, Queens.\n\n"
        "## Priority Score: HIGH"
    )


def fmt(n) -> str:
    try:
        return f"{int(n):,}"
    except Exception:
        return str(n)


def md_to_html(text: str) -> str:
    import markdown as md
    return md.markdown(text or "", extensions=["extra", "sane_lists"])
