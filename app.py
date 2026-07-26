"""CityMind Streamlit entrypoint — thin shell; UI lives under ui/."""
from dotenv import load_dotenv
import streamlit as st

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
  #MainMenu, footer { visibility: hidden; height: 0; }
  header[data-testid="stHeader"] {
    background: transparent;
    border-bottom: none;
  }
  [data-testid="stSidebarCollapsedControl"],
  [data-testid="collapsedControl"],
  button[data-testid="stBaseButton-headerNoPadding"] {
    visibility: visible !important;
    color: #e6edf3 !important;
  }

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

from ui.helpers import init_session_state
from ui.action_loop import run_page_load_evaluation
from ui.sidebar import render_sidebar
from ui.chat import render_chat
from ui.cases import render_cases
from ui.brief_panel import render_viz_panel, render_brief_panel

init_session_state()
run_page_load_evaluation()

with st.sidebar:
    render_sidebar()

_fired = [r for r in st.session_state.metric_results
          if r.get("kind") == "watchlist" and r.get("fired")]
for res in _fired:
    st.markdown(
        f'<div style="background:#2d1015; border:1px solid #f85149; border-radius:8px; '
        f'padding:10px 16px; margin-bottom:8px; font-size:13px;">'
        f'<b style="color:#f85149;">WATCHLIST ALERT</b> — {res.get("detail", "")}</div>',
        unsafe_allow_html=True,
    )

col_main, col_right = st.columns([3, 2])

with col_main:
    render_chat()
    render_cases()

with col_right:
    render_viz_panel()
    render_brief_panel()
