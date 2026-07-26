"""Chat column: demos, agent Q&A, SQL audit expander."""
from __future__ import annotations

import streamlit as st
import streamlit.components.v1 as components

from ui.action_loop import _fetch_chart_backup
from ui.helpers import (
    USE_FALLBACK,
    fallback_answer,
    fallback_brief,
    get_fallback_anomalies,
    get_fallback_flow,
    get_fallback_kpis,
    load_agent,
    load_brief_generator,
    load_suggester,
    md_to_html,
)


def _summarize_rows(question: str, rows: list) -> str:
    first = rows[0]
    cols = list(first.keys())
    if "latitude" in {c.lower() for c in cols}:
        return (f"I've plotted **{len(rows)}** incident locations on the map — "
                "see the visualization panel on the right.")
    numeric = [c for c in cols if isinstance(first.get(c), (int, float))]
    label_col = next((c for c in cols if c not in numeric), cols[0])
    if numeric:
        value_col = numeric[0]
        date_like = any(k in label_col.lower() for k in ("date", "day", "month", "week"))
        if date_like or len(rows) > 20:
            total = sum(int(r.get(value_col) or 0) for r in rows)
            return (f"Here's the trend over **{len(rows)}** periods — "
                    f"**{total:,}** records in total. See the chart for the full curve.")
        top = max(rows, key=lambda r: r.get(value_col) or 0)
        return (f"**{top[label_col]}** leads with **{int(top[value_col]):,}** — "
                f"full breakdown of {len(rows)} rows in the chart.")
    return f"Retrieved {len(rows)} rows — see the chart panel."


def process_question(question: str) -> None:
    with st.spinner("Analyzing..."):
        sql = None
        row_count = 0
        if USE_FALLBACK:
            flow = get_fallback_flow(question)
            response = fallback_answer(question, flow)
            row_count = len(flow["rows"])
            st.session_state.chart_data = {"rows": flow["rows"], "question": flow["title"]}
        else:
            try:
                from core.agent import clear_last_query_result, get_last_query_result
                clear_last_query_result()
            except Exception:
                get_last_query_result = None

            try:
                response = load_agent()(
                    question, user_id=st.session_state.agent_user_id)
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
                else:
                    backup = _fetch_chart_backup(question)
                    if backup:
                        sql = backup.get("sql")
                        row_count = len(backup["rows"])
                        st.session_state.chart_data = backup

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


def run_demo_question(question: str) -> None:
    with st.spinner("Analyzing..."):
        sql = None
        if USE_FALLBACK:
            flow = get_fallback_flow(question)
            response = fallback_answer(question, flow)
            rows = flow["rows"]
            st.session_state.chart_data = {"rows": rows, "question": flow["title"]}
        else:
            rows = []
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
                        bytes_billed=run_query.last_bytes_billed, ok=True,
                        source="demo",
                    )
                except SqlGuardError as e:
                    log_sql_audit(question=question, sql=sql, ok=False,
                                  error=str(e), source="demo")
            except Exception as e:
                print(f"[DEMO QUERY ERROR] {e}")
            if rows:
                st.session_state.chart_data = {"rows": rows, "question": question}
                response = _summarize_rows(question, rows)
            else:
                process_question(question)
                return

    st.session_state.messages.append({
        "question": question,
        "answer": response,
        "answer_summary": response[:200],
        "sql": sql,
        "row_count": len(rows),
    })
    try:
        st.session_state.suggestions = load_suggester()(question, response)
    except Exception:
        st.session_state.suggestions = []
    st.rerun()


def render_chat() -> None:
    sb_col, _ = st.columns([1, 4])
    with sb_col:
        if st.button("☰ KPIs & Alerts",
                     help="Open the left sidebar (anomalies, reset, watchlists)"):
            components.html("""<script>
              const p = window.parent.document;
              const btn = p.querySelector('[data-testid="stSidebarCollapsedControl"]')
                       || p.querySelector('[data-testid="collapsedControl"]')
                       || p.querySelector('button[kind="headerNoPadding"]');
              if (btn) btn.click();
            </script>""", height=0)

    st.markdown('<div class="section-header">Ask CityMind</div>', unsafe_allow_html=True)
    st.markdown(
        '<div style="font-size:11px; color:#8b949e; margin-bottom:8px;">Try a demo question:</div>',
        unsafe_allow_html=True,
    )

    demo_prompts = [
        "Which boroughs had the most complaints last month?",
        "Show daily noise complaint trends over the last 30 days",
        "What are the top 8 complaint types citywide?",
        "Map noise complaints across the city",
    ]
    demo_cols = st.columns(4)
    for i, (col, prompt) in enumerate(zip(demo_cols, demo_prompts)):
        with col:
            if st.button(f"Demo {i + 1}", key=f"demo_{i}",
                         use_container_width=True, help=prompt):
                run_demo_question(prompt)

    for msg in st.session_state.messages:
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
            if USE_FALLBACK:
                anomalies = st.session_state.anomalies or get_fallback_anomalies()
                kpis = st.session_state.kpis or get_fallback_kpis()
                st.session_state.brief_text = fallback_brief(kpis, anomalies)
            else:
                anomalies = st.session_state.anomalies or []
                kpis = st.session_state.kpis or {}
                try:
                    from core.cases import list_cases as _list_cases
                    history = st.session_state.messages or []
                    st.session_state.brief_text = load_brief_generator()(
                        history, anomalies, kpis, _list_cases())
                except Exception as e:
                    from core.data_mode import note_degraded
                    note_degraded(f"brief: {e}")
                    st.session_state.brief_text = (
                        "# Brief unavailable\n\n"
                        f"Live brief generation failed: `{e}`\n\n"
                        "Fix GCP / Vertex access, or set `USE_FALLBACK=true` for Demo mode."
                    )
        st.rerun()

    # Recent SQL audit (trust / judge transparency)
    try:
        from core.sql_audit import list_recent_audits
        audits = list_recent_audits(10)
    except Exception:
        audits = []
    if audits:
        with st.expander(f"Recent queries (SQL audit · {len(audits)})", expanded=False):
            for a in audits:
                status = "ok" if a.get("ok") else f"blocked: {a.get('error', '')[:80]}"
                st.markdown(
                    f"**{str(a.get('at', ''))[:19]}** · {a.get('source', '')} · "
                    f"{a.get('row_count', 0)} rows · {status}"
                )
                if a.get("question"):
                    st.caption(a["question"][:200])
                if a.get("sql"):
                    st.code(a["sql"][:1500], language="sql")
