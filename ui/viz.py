"""Chart / map / forecast / drill renderers."""
from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st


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


def render_drill(rows: list | None, x_col: str, y_col: str, kind: str):
    if not rows:
        st.caption("No data for this drill.")
        return
    df = pd.DataFrame(rows)
    if x_col not in df.columns or y_col not in df.columns:
        st.dataframe(df, use_container_width=True)
        return
    df[x_col] = df[x_col].astype(str)
    if kind == "line":
        fig = px.line(df, x=x_col, y=y_col, template="plotly_dark")
        fig.update_traces(line_color="#58a6ff", line_width=2)
    else:
        fig = px.bar(df, x=x_col, y=y_col, template="plotly_dark",
                     color_discrete_sequence=["#58a6ff"])
    fig.update_layout(
        plot_bgcolor="#0d1117", paper_bgcolor="#0d1117", font_color="#e6edf3",
        margin=dict(l=10, r=10, t=10, b=10), height=220,
        xaxis=dict(gridcolor="#21262d"), yaxis=dict(gridcolor="#21262d"),
    )
    st.plotly_chart(fig, use_container_width=True)
