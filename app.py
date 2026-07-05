import os
import json
import re
from pathlib import Path

import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import pandas as pd
import markdown as md
from dotenv import load_dotenv


def md_to_html(text: str) -> str:
    """Convert LLM markdown answers to HTML so they render inside styled divs."""
    return md.markdown(text or "", extensions=["extra", "sane_lists"])

load_dotenv()

st.set_page_config(
    page_title="CityMind | Community Intelligence Copilot",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
  .stApp { background-color: #0d1117; color: #e6edf3; }
  [data-testid="stSidebar"] { background-color: #161b22; border-right: 1px solid #30363d; }
  #MainMenu, footer, header { visibility: hidden; }

  .kpi-card {
    background: linear-gradient(135deg, #1c2128, #21262d);
    border: 1px solid #30363d;
    border-radius: 10px;
    padding: 14px 18px;
    margin-bottom: 10px;
  }
  .kpi-label { font-size: 11px; color: #8b949e; text-transform: uppercase; letter-spacing: 1px; }
  .kpi-value { font-size: 26px; font-weight: 700; color: #58a6ff; margin-top: 2px; }
  .kpi-sub   { font-size: 11px; color: #3fb950; margin-top: 2px; }

  .anomaly-card {
    border-radius: 8px;
    padding: 10px 14px;
    margin-bottom: 8px;
    border-left: 4px solid;
  }
  .anomaly-high   { background: #2d1015; border-color: #f85149; }
  .anomaly-medium { background: #271c00; border-color: #d29922; }
  .anomaly-low    { background: #0d2615; border-color: #3fb950; }
  .anomaly-title  { font-weight: 600; font-size: 13px; color: #e6edf3; }
  .anomaly-desc   { font-size: 11px; color: #8b949e; margin-top: 4px; line-height: 1.4; }
  .anomaly-badge  { font-size: 10px; font-weight: 700; padding: 2px 6px; border-radius: 4px; display: inline-block; margin-bottom: 4px; }
  .badge-high   { background: #f85149; color: #fff; }
  .badge-medium { background: #d29922; color: #000; }
  .badge-low    { background: #3fb950; color: #000; }

  .chat-user {
    background: #1c2128;
    border: 1px solid #30363d;
    border-radius: 12px 12px 4px 12px;
    padding: 12px 16px;
    margin: 8px 0;
    max-width: 85%;
    float: right;
    clear: both;
    color: #e6edf3;
    font-size: 14px;
  }
  .chat-agent {
    background: #161b22;
    border: 1px solid #21262d;
    border-left: 3px solid #58a6ff;
    border-radius: 4px 12px 12px 12px;
    padding: 14px 16px;
    margin: 8px 0;
    max-width: 90%;
    float: left;
    clear: both;
    color: #e6edf3;
    font-size: 14px;
    line-height: 1.6;
  }
  .chat-label { font-size: 10px; color: #8b949e; margin-bottom: 4px; letter-spacing: 1px; }
  .clearfix { clear: both; }

  .stTextInput > div > div > input {
    background-color: #21262d;
    border: 1px solid #30363d;
    color: #e6edf3;
    border-radius: 8px;
  }
  .stButton > button {
    background: linear-gradient(135deg, #1f6feb, #388bfd);
    color: white;
    border: none;
    border-radius: 8px;
    font-weight: 600;
  }
  .stButton > button:hover { opacity: 0.85; }

  .brief-container {
    background: #161b22;
    border: 1px solid #30363d;
    border-top: 3px solid #58a6ff;
    border-radius: 8px;
    padding: 20px 24px;
    margin-top: 16px;
    font-size: 14px;
    line-height: 1.7;
  }
  .section-header {
    font-size: 11px;
    font-weight: 600;
    color: #8b949e;
    text-transform: uppercase;
    letter-spacing: 1.5px;
    margin: 20px 0 10px;
    padding-bottom: 6px;
    border-bottom: 1px solid #21262d;
  }
  .empty-chart {
    background: #161b22;
    border: 1px dashed #30363d;
    border-radius: 8px;
    padding: 48px 24px;
    text-align: center;
    color: #484f58;
    font-size: 13px;
  }
</style>
""", unsafe_allow_html=True)


# ── Session state ─────────────────────────────────────────────────────────────
for key, default in [
    ("messages", []),
    ("chart_data", None),
    ("brief_text", None),
    ("anomalies", []),
    ("kpis", {}),
    ("suggestions", []),
]:
    if key not in st.session_state:
        st.session_state[key] = default


# ── Cached loaders ────────────────────────────────────────────────────────────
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

@st.cache_data(show_spinner=False, ttl=3600)
def load_forecast() -> dict:
    from core.forecast import get_forecast
    return get_forecast()


# ── Fallback helpers ──────────────────────────────────────────────────────────
FALLBACK_PATH = Path(__file__).parent / "data" / "fallback"
USE_FALLBACK = os.getenv("USE_FALLBACK", "false").lower() == "true"

def get_fallback_kpis() -> dict:
    return json.loads((FALLBACK_PATH / "query_result.json").read_text()).get("kpis", {})

def get_fallback_anomalies() -> list:
    return json.loads((FALLBACK_PATH / "anomalies.json").read_text()).get("anomalies", [])

def get_fallback_flow(question: str) -> dict:
    """Pick the canned demo flow that best matches the question (no network)."""
    flows = json.loads((FALLBACK_PATH / "query_result.json").read_text())["demo_flows"]
    q = question.lower()
    if any(w in q for w in ("trend", "daily", "over the last", "noise")):
        return flows["daily_trend"]
    if any(w in q for w in ("type", "types", "kind", "category")):
        return flows["top_complaint_types"]
    return flows["neighborhoods_most_complaints"]

def fallback_answer(question: str, flow: dict) -> str:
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


# ── Chart renderer ────────────────────────────────────────────────────────────
def render_map(df: pd.DataFrame, title: str):
    df = df.dropna(subset=["latitude", "longitude"])
    if df.empty:
        st.dataframe(df, use_container_width=True)
        return
    fig = px.density_mapbox(
        df,
        lat="latitude",
        lon="longitude",
        radius=8,
        center=dict(lat=40.71, lon=-74.0),
        zoom=8.7,
        mapbox_style="carto-darkmatter",
        title=title[:80],
        color_continuous_scale=["#0d1117", "#1f6feb", "#58a6ff", "#f85149"],
    )
    fig.update_layout(
        paper_bgcolor="#0d1117",
        font_color="#e6edf3",
        margin=dict(l=10, r=10, t=50, b=10),
        height=480,
        coloraxis_showscale=False,
    )
    st.plotly_chart(fig, use_container_width=True)
    st.caption(f"{len(df):,} incident locations plotted")


def render_forecast(data: dict):
    actuals = pd.DataFrame(data.get("actuals", []))
    forecast = pd.DataFrame(data.get("forecast", []))
    if actuals.empty or forecast.empty:
        return

    fig = go.Figure()
    # Confidence band: upper first, then lower filled down to it.
    fig.add_trace(go.Scatter(
        x=forecast["date"], y=forecast["upper"],
        mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip",
    ))
    fig.add_trace(go.Scatter(
        x=forecast["date"], y=forecast["lower"],
        mode="lines", line=dict(width=0), fill="tonexty",
        fillcolor="rgba(88, 166, 255, 0.15)", name="90% confidence",
    ))
    fig.add_trace(go.Scatter(
        x=actuals["date"], y=actuals["complaint_count"],
        mode="lines", line=dict(color="#58a6ff", width=2), name="Actual",
    ))
    fig.add_trace(go.Scatter(
        x=forecast["date"], y=forecast["forecast"],
        mode="lines", line=dict(color="#d29922", width=2, dash="dash"),
        name="Forecast",
    ))
    fig.update_layout(
        plot_bgcolor="#0d1117",
        paper_bgcolor="#0d1117",
        font_color="#e6edf3",
        margin=dict(l=20, r=20, t=30, b=30),
        height=300,
        xaxis=dict(gridcolor="#21262d"),
        yaxis=dict(gridcolor="#21262d", title="Complaints/day"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
    )
    st.plotly_chart(fig, use_container_width=True)


def render_chart(rows: list, title: str):
    if not rows:
        return
    df = pd.DataFrame(rows)
    cols_lower = {c.lower(): c for c in df.columns}
    if "latitude" in cols_lower and "longitude" in cols_lower:
        df = df.rename(columns={cols_lower["latitude"]: "latitude",
                                cols_lower["longitude"]: "longitude"})
        render_map(df, title)
        return

    numeric_cols = df.select_dtypes(include="number").columns.tolist()
    text_cols = [c for c in df.columns if c not in numeric_cols]

    if not numeric_cols:
        st.dataframe(df, use_container_width=True)
        return

    y_col = numeric_cols[0]
    x_col = text_cols[0] if text_cols else df.columns[0]

    date_keywords = {"date", "day", "month", "week", "time", "period", "year"}
    is_timeseries = any(k in x_col.lower() for k in date_keywords) or len(df) > 20

    layout_common = dict(
        plot_bgcolor="#0d1117",
        paper_bgcolor="#0d1117",
        font_color="#e6edf3",
        margin=dict(l=20, r=20, t=50, b=40),
        xaxis=dict(gridcolor="#21262d"),
        yaxis=dict(gridcolor="#21262d"),
    )

    if is_timeseries:
        fig = px.line(df, x=x_col, y=y_col, title=title[:80], template="plotly_dark")
        fig.update_traces(line_color="#58a6ff", line_width=2)
        fig.add_scatter(x=df[x_col], y=df[y_col], mode="markers",
                        marker=dict(color="#388bfd", size=5), showlegend=False)
    else:
        fig = px.bar(df, x=x_col, y=y_col, title=title[:80], template="plotly_dark",
                     color_discrete_sequence=["#58a6ff"])
        fig.update_traces(marker_color="#58a6ff")
        if len(df) > 10:
            fig.update_xaxes(tickangle=45)

    fig.update_layout(**layout_common)
    st.plotly_chart(fig, use_container_width=True)


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("""
    <div style="text-align:center; padding:16px 0 8px;">
      <div style="font-size:22px; font-weight:700; color:#58a6ff; letter-spacing:1px;">CityMind</div>
      <div style="font-size:11px; color:#8b949e; margin-top:2px;">Community Intelligence Copilot</div>
    </div>
    <hr style="border-color:#21262d; margin:10px 0;">
    """, unsafe_allow_html=True)

    st.markdown('<div class="section-header">KPIs — Latest 30 Days of Data</div>', unsafe_allow_html=True)

    if not st.session_state.kpis:
        try:
            st.session_state.kpis = load_kpi_fetcher()()
        except Exception:
            st.session_state.kpis = get_fallback_kpis()

    k = st.session_state.kpis
    st.markdown(f"""
    <div class="kpi-card">
      <div class="kpi-label">Total Complaints</div>
      <div class="kpi-value">{fmt(k.get('total_complaints_30d', 0))}</div>
      <div class="kpi-sub">Last 30 days</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Open Cases</div>
      <div class="kpi-value">{fmt(k.get('open_cases', 0))}</div>
      <div class="kpi-sub">Awaiting resolution</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Avg Resolution Time</div>
      <div class="kpi-value">{k.get('avg_resolution_hours', 0)}h</div>
      <div class="kpi-sub">City average</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Highest Volume Borough</div>
      <div class="kpi-value" style="font-size:18px;">{k.get('most_active_borough', 'N/A')}</div>
      <div class="kpi-sub">Most active this period</div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown('<div class="section-header">AI Anomaly Alerts</div>', unsafe_allow_html=True)

    if not st.session_state.anomalies:
        try:
            st.session_state.anomalies = load_anomaly_fetcher()()
        except Exception:
            st.session_state.anomalies = get_fallback_anomalies()

    if st.button("Refresh Anomalies", use_container_width=True):
        try:
            st.session_state.anomalies = load_anomaly_fetcher()()
        except Exception:
            st.session_state.anomalies = get_fallback_anomalies()

    for anomaly in st.session_state.anomalies:
        sev = anomaly.get("severity", "low")
        st.markdown(f"""
        <div class="anomaly-card anomaly-{sev}">
          <span class="anomaly-badge badge-{sev}">{sev.upper()}</span>
          <div class="anomaly-title">{anomaly.get('label', '')}</div>
          <div class="anomaly-desc">{anomaly.get('description', '')}</div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("""
    <hr style="border-color:#21262d; margin:14px 0 8px;">
    <div style="font-size:10px; color:#484f58; text-align:center;">
      Powered by Gemini · BigQuery ML · Google ADK<br>
      NYC 311 Open Dataset (2010 – Nov 2021)
    </div>
    """, unsafe_allow_html=True)


# ── Main layout ───────────────────────────────────────────────────────────────
col_main, col_right = st.columns([3, 2])

with col_main:
    st.markdown('<div class="section-header">Ask CityMind</div>', unsafe_allow_html=True)

    st.markdown("""
    <div style="font-size:11px; color:#8b949e; margin-bottom:8px;">Try a demo question:</div>
    """, unsafe_allow_html=True)

    def process_question(question: str) -> None:
        """Run a question through the agent (or fallback), store answer + chart, rerun."""
        with st.spinner("Analyzing..."):
            sql = None
            row_count = 0
            if USE_FALLBACK:
                flow = get_fallback_flow(question)
                response = fallback_answer(question, flow)
                row_count = len(flow["rows"])
                st.session_state.chart_data = {"rows": flow["rows"], "question": flow["title"]}
            else:
                # Reuse the rows the agent's query_data tool fetches instead of
                # paying for a second Gemini + BigQuery round trip.
                try:
                    from core.agent import clear_last_query_result, get_last_query_result
                    clear_last_query_result()
                except Exception:
                    get_last_query_result = None

                try:
                    response = load_agent()(question)
                except Exception as e:
                    response = f"Error: {e}. Please check your API key and try again."

                if get_last_query_result:
                    result = get_last_query_result()
                    sql = result.get("sql")
                    row_count = len(result.get("rows") or [])
                    if result.get("rows"):
                        st.session_state.chart_data = {
                            "rows": result["rows"],
                            "question": question,
                        }

        st.session_state.messages.append({
            "question": question,
            "answer": response,
            "answer_summary": response[:200],
            "sql": sql,
            "row_count": row_count,
        })

        try:
            st.session_state.suggestions = load_suggester()(question, response)
        except Exception:
            st.session_state.suggestions = []
        st.rerun()

    demo_prompts = [
        "Which boroughs had the most complaints last month?",
        "Show daily noise complaint trends over the last 30 days",
        "What are the top 8 complaint types citywide?",
        "Map noise complaints across the city",
    ]
    demo_cols = st.columns(4)
    for i, (col, prompt) in enumerate(zip(demo_cols, demo_prompts)):
        with col:
            if st.button(f"Demo {i + 1}", key=f"demo_{i}", use_container_width=True, help=prompt):
                process_question(prompt)

    for i, msg in enumerate(st.session_state.messages):
        st.markdown(f"""
        <div class="chat-user">
          <div class="chat-label">YOU</div>
          {msg['question']}
        </div>
        <div class="clearfix"></div>
        <div class="chat-agent">
          <div class="chat-label">CITYMIND</div>
          {md_to_html(msg['answer'])}
        </div>
        <div class="clearfix"></div>
        """, unsafe_allow_html=True)
        if msg.get("sql"):
            with st.expander(f"View SQL ({msg.get('row_count', 0)} rows)", expanded=False):
                st.code(msg["sql"], language="sql")

    if st.session_state.messages and st.session_state.suggestions:
        st.markdown(
            '<div style="font-size:11px; color:#8b949e; margin:6px 0 4px;">Suggested follow-ups:</div>',
            unsafe_allow_html=True,
        )
        sug_cols = st.columns(len(st.session_state.suggestions))
        for i, (col, sug) in enumerate(zip(sug_cols, st.session_state.suggestions)):
            with col:
                if st.button(sug, key=f"sug_{len(st.session_state.messages)}_{i}",
                             use_container_width=True):
                    process_question(sug)

    with st.form(key="chat_form", clear_on_submit=True):
        user_input = st.text_input(
            "question",
            placeholder="e.g. Which neighborhoods have the most open cases?",
            label_visibility="collapsed",
        )
        col_send, col_brief = st.columns([3, 1])
        with col_send:
            submitted = st.form_submit_button("Send", use_container_width=True)
        with col_brief:
            gen_brief_btn = st.form_submit_button("Generate Brief", use_container_width=True)

    if submitted and user_input.strip():
        process_question(user_input.strip())

    if gen_brief_btn:
        with st.spinner("Generating Executive Decision Brief..."):
            anomalies = st.session_state.anomalies or get_fallback_anomalies()
            kpis = st.session_state.kpis or get_fallback_kpis()
            if USE_FALLBACK:
                st.session_state.brief_text = fallback_brief(kpis, anomalies)
            else:
                try:
                    history = st.session_state.messages or []
                    st.session_state.brief_text = load_brief_generator()(history, anomalies, kpis)
                except Exception as e:
                    st.session_state.brief_text = fallback_brief(kpis, anomalies)
        st.rerun()


with col_right:
    st.markdown('<div class="section-header">Data Visualization</div>', unsafe_allow_html=True)

    if st.session_state.chart_data:
        cd = st.session_state.chart_data
        render_chart(cd["rows"], cd["question"])
        csv_bytes = pd.DataFrame(cd["rows"]).to_csv(index=False).encode("utf-8")
        st.download_button(
            "Download data (CSV)",
            data=csv_bytes,
            file_name="citymind_query_result.csv",
            mime="text/csv",
            use_container_width=True,
        )
    else:
        st.markdown("""
        <div class="empty-chart">
          Chart will appear here after your first data query.
        </div>
        """, unsafe_allow_html=True)

    st.markdown('<div class="section-header">14-Day Complaint Volume Forecast</div>',
                unsafe_allow_html=True)
    try:
        render_forecast(load_forecast())
        st.caption("BigQuery ML ARIMA_PLUS forecast with 90% confidence interval")
    except Exception as e:
        st.markdown(f'<div class="empty-chart">Forecast unavailable: {e}</div>',
                    unsafe_allow_html=True)

    if st.session_state.brief_text:
        st.markdown('<div class="section-header">Executive Decision Brief</div>',
                    unsafe_allow_html=True)
        st.markdown(
            f'<div class="brief-container">{md_to_html(st.session_state.brief_text)}</div>',
            unsafe_allow_html=True,
        )
        col_dl, col_clear = st.columns(2)
        with col_dl:
            st.download_button(
                "Download Brief (.md)",
                data=st.session_state.brief_text,
                file_name="citymind_brief.md",
                mime="text/markdown",
                use_container_width=True,
            )
        with col_clear:
            if st.button("Clear Brief", use_container_width=True):
                st.session_state.brief_text = None
                st.rerun()
