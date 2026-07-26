"""Left sidebar: KPIs, anomalies, watchlists, demo controls."""
from __future__ import annotations

import streamlit as st

from core.data_mode import get_mode, get_reasons, note_degraded, reset_reasons, use_fallback
from ui.action_loop import (
    investigate_anomaly,
    reset_demo_data,
    run_page_load_evaluation,
)
from ui.helpers import (
    cached_anomalies,
    cached_kpis,
    clear_data_caches,
    fmt,
    load_forecast,
)


def _render_data_mode_banner() -> None:
    """Live / Demo / Degraded provenance — never leave canned data unlabeled."""
    mode = get_mode()
    reasons = get_reasons()
    if mode == "demo":
        bg, border, label, detail = (
            "#21262d", "#d29922", "DEMO",
            "USE_FALLBACK=true — canned data, not live BigQuery",
        )
    elif mode == "degraded":
        why = "; ".join(reasons[:3]) if reasons else "one or more live loaders failed"
        bg, border, label, detail = (
            "#3d1f1f", "#f85149", "DEGRADED",
            why,
        )
    else:
        bg, border, label, detail = (
            "#12261e", "#3fb950", "LIVE",
            "BigQuery / BQML — frozen NYC 311 snapshot through Nov 2021",
        )
    st.markdown(
        f'<div style="background:{bg}; border:1px solid {border}; border-radius:6px; '
        f'padding:8px 10px; margin:0 0 10px; font-size:11px; color:#e6edf3;">'
        f'<b style="letter-spacing:0.04em;">{label}</b>'
        f'<div style="color:#8b949e; margin-top:4px; line-height:1.35;">{detail}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )


def render_sidebar() -> None:
    # Clear prior-run reasons, then reload so note_degraded fires on live misses.
    reset_reasons()

    st.markdown("""
    <div style="text-align:center; padding:16px 0 8px;">
      <div style="font-size:22px; font-weight:700; color:#58a6ff; letter-spacing:1px;">CityMind</div>
      <div style="font-size:11px; color:#8b949e; margin-top:2px;">Community Intelligence Copilot</div>
    </div>
    """, unsafe_allow_html=True)

    # Bypass cache when refreshing provenance after a failure would stick otherwise:
    # first paint uses cache; empty live KPIs re-mark degraded below.
    st.session_state.kpis = cached_kpis()
    st.session_state.anomalies = cached_anomalies()
    try:
        fc = load_forecast()
        if not use_fallback() and not (fc.get("actuals") and fc.get("forecast")):
            note_degraded("forecast: unavailable")
    except Exception as e:
        note_degraded(f"forecast: {e}")

    if not use_fallback():
        if not (st.session_state.kpis or {}).get("total_complaints_30d"):
            note_degraded("kpis: unavailable")

    _render_data_mode_banner()
    st.markdown('<hr style="border-color:#21262d; margin:10px 0;">', unsafe_allow_html=True)

    st.markdown('<div class="section-header">KPIs — Latest 30 Days of Data</div>',
                unsafe_allow_html=True)

    k = st.session_state.kpis or {}
    if not k:
        st.caption("KPIs unavailable — see data-mode banner above.")
    else:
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

    if st.button("Refresh Anomalies", use_container_width=True):
        clear_data_caches()
        st.session_state.anomalies = cached_anomalies()
        st.session_state.kpis = cached_kpis()

    # Action Loop walkthrough chip
    st.markdown(
        '<div style="font-size:11px; color:#8b949e; margin:8px 0 4px;">'
        '<b style="color:#58a6ff;">Action Loop demo</b> — pick a Missed Collection / '
        'Brooklyn alert → Investigate → Draft email → Mark actioned → Evaluate outcome'
        '</div>',
        unsafe_allow_html=True,
    )
    if st.button("Find improved-outcome demo alert", use_container_width=True,
                 help="Focus the first Missed Collection anomaly if present"):
        target = next(
            (a for a in st.session_state.anomalies
             if "missed" in str(a.get("complaint_type", "")).lower()
             or "brooklyn" in str(a.get("borough", "")).lower()),
            st.session_state.anomalies[0] if st.session_state.anomalies else None,
        )
        if target:
            st.session_state._highlight_anomaly = target.get("id")
            st.info(
                f"Look for **{target.get('label') or target.get('complaint_type')}** "
                f"below — click **Investigate**, then Mark actioned after the playbook."
            )

    try:
        from core.cases import anomaly_key, list_cases
        existing_case_ids = {c["id"] for c in list_cases()}
    except Exception:
        anomaly_key, existing_case_ids = None, set()

    for idx, anomaly in enumerate(st.session_state.anomalies):
        sev = anomaly.get("severity", "low")
        st.markdown(f"""
        <div class="anomaly-card anomaly-{sev}">
          <span class="anomaly-badge badge-{sev}">{sev.upper()}</span>
          <div class="anomaly-title">{anomaly.get('label', '')}</div>
          <div class="anomaly-desc">{anomaly.get('description', '')}</div>
        </div>
        """, unsafe_allow_html=True)
        if anomaly_key:
            key = anomaly_key(anomaly)
            if key in existing_case_ids:
                if st.button("View case ↓", key=f"view_{idx}", use_container_width=True):
                    st.session_state.focus_case_id = key
                    st.rerun()
            else:
                st.caption("Opens drill-downs + agency playbook ↓")
                if st.button("Investigate", key=f"inv_{idx}", use_container_width=True):
                    with st.spinner("Opening case and running drill-downs..."):
                        try:
                            case = investigate_anomaly(anomaly)
                            st.session_state.focus_case_id = case["id"]
                        except Exception as e:
                            st.error(f"Investigate failed: {e}")
                    st.rerun()

    st.markdown('<div class="section-header">Watchlists</div>', unsafe_allow_html=True)
    try:
        from core.metrics import list_rules, delete_rule
        watch_rules = [r for r in list_rules() if r.get("kind") == "watchlist"]
    except Exception:
        watch_rules = []

    results_by_rule = {r.get("rule_id"): r for r in st.session_state.metric_results}
    if not watch_rules:
        st.caption("No watchlists yet. Add one from an active case.")
    for rule in watch_rules:
        res = results_by_rule.get(rule["id"], {})
        fired = res.get("fired", False)
        dot = "#f85149" if fired else "#3fb950"
        label = (f"{(rule.get('borough') or 'Citywide').title()} · "
                 f"{rule.get('complaint_type') or 'All complaints'}")
        delta = res.get("delta_pct")
        delta_txt = (
            f"{delta:+.1f}% vs prior {rule.get('window_days', 7)}d"
            if delta is not None else "not evaluated yet"
        )
        col_w, col_x = st.columns([5, 1])
        with col_w:
            st.markdown(
                f'<div style="font-size:12px; margin:2px 0;">'
                f'<span style="color:{dot};">●</span> {label}<br>'
                f'<span style="font-size:10px; color:#8b949e;">{delta_txt} '
                f'(fires at +{rule.get("threshold_pct", 20)}%)</span></div>',
                unsafe_allow_html=True,
            )
        with col_x:
            if st.button("✕", key=f"del_rule_{rule['id']}", help="Remove watchlist"):
                delete_rule(rule["id"])
                st.session_state.metrics_evaluated = False
                st.rerun()

    if watch_rules and st.button("Re-evaluate now", use_container_width=True):
        run_page_load_evaluation(force=True)
        st.rerun()

    st.markdown('<div class="section-header">Demo Controls</div>', unsafe_allow_html=True)
    with st.popover("Reset demo data", use_container_width=True):
        st.markdown(
            "This deletes **all cases, watchlists, metric results, and SQL audit**. "
            "The 311 data itself is untouched."
        )
        if st.button("Yes, wipe everything", type="primary", use_container_width=True):
            reset_demo_data()
            st.rerun()

    st.markdown("""
    <hr style="border-color:#21262d; margin:14px 0 8px;">
    <div style="font-size:10px; color:#484f58; text-align:center;">
      Powered by Gemini · BigQuery ML · Google ADK<br>
      NYC 311 Open Dataset (2010 – Nov 2021)
    </div>
    """, unsafe_allow_html=True)
