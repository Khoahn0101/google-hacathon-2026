"""Right column: chart, forecast, executive brief."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ui.helpers import load_forecast, md_to_html
from ui.viz import render_chart, render_forecast


def render_viz_panel() -> None:
    st.markdown('<div class="section-header">Data Visualization</div>',
                unsafe_allow_html=True)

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


def render_brief_panel() -> None:
    if not st.session_state.brief_text:
        return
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
