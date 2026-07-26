"""Cases panel: drills, playbooks, email agent, outcomes, evidence pack."""
from __future__ import annotations

import streamlit as st

from ui.action_loop import (
    mark_case_actioned,
    render_outcome_chart,
    run_page_load_evaluation,
)
from ui.helpers import STATUS_COLORS
from ui.viz import render_drill


def render_cases() -> None:
    st.markdown('<div class="section-header">Cases</div>', unsafe_allow_html=True)
    try:
        from core.cases import list_cases, transition, save_case_fields
        from core.playbook import load_playbooks, format_actions, mailto_link
        all_cases = list_cases()
    except Exception as e:
        all_cases = []
        st.caption(f"Case store unavailable: {e}")
        return

    closed_cases = [c for c in all_cases if c.get("status") == "closed"]
    show_closed = st.checkbox(
        f"Show closed cases ({len(closed_cases)})",
        key="show_closed_cases",
    ) if closed_cases else False
    visible_cases = all_cases if show_closed else [
        c for c in all_cases if c.get("status") != "closed"
    ]

    if not all_cases:
        st.caption("No cases yet. Click **Investigate** on an anomaly in the sidebar (left).")
    elif not visible_cases:
        st.caption("All cases are closed. Tick 'Show closed cases' to review them.")

    focus_id = st.session_state.get("focus_case_id")

    for case in visible_cases:
        _render_case(case, focus_id=focus_id)


def _render_case(case: dict, *, focus_id: str | None) -> None:
    from core.cases import transition, save_case_fields
    from core.playbook import load_playbooks, format_actions, mailto_link

    anomaly = case.get("anomaly", {})
    status = case.get("status", "open")
    color = STATUS_COLORS.get(status, "#8b949e")
    playbook_meta = (load_playbooks() or {}).get(case.get("playbook_id") or "", {})
    owner = playbook_meta.get("owner_agency", "")
    drill_count = len([d for d in (case.get("drills") or {}).values() if d])
    title = (f"[{status.upper()}] {anomaly.get('complaint_type', 'N/A')} — "
             f"{str(anomaly.get('borough', 'N/A')).title()} · "
             f"{anomaly.get('detected_date', '')}"
             + (f" · {owner}" if owner else "")
             + (f" · {drill_count} drills" if drill_count else ""))
    is_focus = case["id"] == focus_id
    with st.expander(title, expanded=(is_focus or status in ("investigating", "escalated", "monitoring"))):
        if is_focus and status == "investigating":
            st.info(
                "**What to do:** (1) Review drill-down tabs. "
                "(2) Check off playbook steps and **Draft with AI**. "
                "(3) **Mark actioned** — CityMind measures whether volume improved."
            )
        st.markdown(
            f'<span style="color:{color}; font-weight:700; font-size:12px;">● {status.upper()}</span>'
            f'<span style="color:#8b949e; font-size:11px;"> &nbsp;case id: <code>{case["id"]}</code></span>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f"<div style='font-size:13px; color:#e6edf3; margin:6px 0;'>"
            f"{anomaly.get('description', '')}</div>",
            unsafe_allow_html=True,
        )

        drills = case.get("drills") or {}
        if drills:
            tabs = st.tabs([
                "Top ZIPs", "Hour of day", "Agencies", "±14-day volume",
                "Resolution", "Repeat addresses",
            ])
            with tabs[0]:
                render_drill(drills.get("top_zips"), "incident_zip", "complaint_count", "bar")
            with tabs[1]:
                render_drill(drills.get("hour_of_day"), "hour", "complaint_count", "bar")
            with tabs[2]:
                render_drill(drills.get("agencies"), "agency_name", "complaint_count", "bar")
            with tabs[3]:
                render_drill(drills.get("peer_days"), "date", "complaint_count", "line")
            with tabs[4]:
                res_rows = drills.get("resolution_hours") or []
                if res_rows:
                    r0 = res_rows[0]
                    c1, c2, c3 = st.columns(3)
                    c1.metric("Closed", int(r0.get("closed_count") or 0))
                    avg = r0.get("avg_resolution_hours")
                    c2.metric("Avg hours", f"{float(avg):.1f}" if avg is not None else "n/a")
                    med = r0.get("median_resolution_hours")
                    c3.metric("Median hours", f"{float(med):.1f}" if med is not None else "n/a")
                else:
                    st.caption("No resolution data for this window.")
            with tabs[5]:
                render_drill(drills.get("repeat_addresses"), "incident_address",
                             "complaint_count", "bar")

        playbook = (load_playbooks() or {}).get(case.get("playbook_id") or "", {})
        if playbook:
            st.markdown(
                f"<div style='font-size:12px; color:#8b949e; margin-top:8px;'>"
                f"Playbook: <b style='color:#e6edf3;'>{playbook.get('title', '')}</b> · "
                f"Owner: {playbook.get('owner_agency', '')} · {playbook.get('sla_hint', '')}</div>",
                unsafe_allow_html=True,
            )
            completed = set(case.get("completed_steps", []))
            new_completed = []
            for step in format_actions(playbook):
                checked = st.checkbox(
                    f"[{step['action'].upper()}] ({step['role']}) {step['text']}",
                    value=step["key"] in completed,
                    key=f"step_{case['id']}_{step['key']}",
                    disabled=status not in ("investigating", "reopened"),
                )
                if checked:
                    new_completed.append(step["key"])
            if set(new_completed) != completed and status in ("investigating", "reopened"):
                save_case_fields(case["id"], {"completed_steps": new_completed})

            # Escalation playbook v2
            esc = playbook.get("escalation") or {}
            if status == "escalated" and esc:
                st.warning(
                    f"**Escalation playbook** — next owner: **{esc.get('next_owner', '')}**. "
                    "Prior action did not beat baselines."
                )
                for step in esc.get("steps") or []:
                    st.markdown(
                        f"- `[{str(step.get('action', '')).upper()}]` "
                        f"({step.get('role', '')}) {step.get('text', '')}"
                    )

            from core.email_agent import draft_email, send_email, list_outbox

            st.markdown(
                '<div style="font-size:12px; color:#8b949e; margin-top:10px;">'
                'AI Email Agent — drafts the agency handoff from this case\'s data '
                '(demo outbox via handoff provider, no real delivery)</div>',
                unsafe_allow_html=True,
            )
            draft_key = f"email_draft_{case['id']}"
            col_draft, col_mailto = st.columns([1, 1])
            with col_draft:
                if st.button("Draft with AI", key=f"draft_{case['id']}",
                             use_container_width=True):
                    with st.spinner("Gemini is drafting the handoff email..."):
                        st.session_state[draft_key] = draft_email(case, playbook)
                    st.rerun()
            with col_mailto:
                st.markdown(
                    f'<a href="{mailto_link(case, playbook)}" target="_blank" '
                    f'style="font-size:12px; color:#58a6ff;">Open in mail app (template)</a>',
                    unsafe_allow_html=True,
                )

            draft = st.session_state.get(draft_key)
            if draft:
                origin = ("drafted by Gemini from case data"
                          if draft.get("drafted_by") == "gemini"
                          else "from playbook template")
                st.caption(f"To: **{draft['to']}** ({draft['to_role']}) · {origin}")
                subject = st.text_input("Subject", value=draft["subject"],
                                        key=f"subj_{case['id']}")
                body = st.text_area("Body", value=draft["body"], height=220,
                                    key=f"body_{case['id']}")
                if st.button("Send (demo)", key=f"send_{case['id']}",
                             type="primary", use_container_width=True):
                    send_email(case["id"], {**draft, "subject": subject, "body": body})
                    del st.session_state[draft_key]
                    st.rerun()

            sent = list_outbox(case["id"])
            if sent:
                with st.expander(f"Sent emails ({len(sent)})", expanded=False):
                    for rec in sent:
                        st.markdown(
                            f'<div style="font-size:12px; border-left:3px solid #3fb950; '
                            f'padding:6px 10px; background:#161b22; margin:4px 0;">'
                            f'<b style="color:#3fb950;">{rec.get("status", "")}</b> · '
                            f'{str(rec.get("sent_at", ""))[:16]} · to {rec.get("to", "")}<br>'
                            f'<b>{rec.get("subject", "")}</b></div>',
                            unsafe_allow_html=True,
                        )
                        st.code(rec.get("body", ""), language=None)

            if status in ("actioned", "monitoring", "closed", "escalated"):
                from core.playbook import format_handoff_card
                with st.expander("Ops handoff card (copy for Slack / ticket)",
                                 expanded=False):
                    st.code(format_handoff_card(case, playbook), language=None)

            # Evidence pack download
            try:
                from core.evidence import build_evidence_pack
                pack = build_evidence_pack(case, playbook)
                st.download_button(
                    "Download evidence pack (ZIP)",
                    data=pack,
                    file_name=f"citymind_evidence_{case['id'][:40].replace('|', '_')}.zip",
                    mime="application/zip",
                    key=f"ev_{case['id']}",
                    use_container_width=True,
                )
            except Exception as e:
                st.caption(f"Evidence pack unavailable: {e}")

        notes = st.text_area("Case notes", value=case.get("notes", ""),
                             key=f"notes_{case['id']}", height=68)
        if notes != case.get("notes", ""):
            save_case_fields(case["id"], {"notes": notes})

        outcome = case.get("outcome")
        if outcome:
            v = outcome.get("verdict", "")
            confidence = outcome.get("confidence", "")
            if v == "insufficient_data":
                st.error(
                    f"**INSUFFICIENT DATA** (confidence: {confidence or 'low'}) — "
                    f"{outcome.get('detail', '')}"
                )
            else:
                v_color = {"improved": "#3fb950", "no_improvement": "#f85149"}.get(
                    v, "#d29922")
                st.markdown(
                    f'<div style="border-left:3px solid {v_color}; padding:6px 10px; '
                    f'font-size:12px; background:#161b22; margin:6px 0;">'
                    f'<b style="color:{v_color};">Outcome: {v.replace("_", " ").upper()}</b>'
                    f' · confidence: {confidence or "n/a"}<br>'
                    f'{outcome.get("detail", "")}</div>',
                    unsafe_allow_html=True,
                )
                m1, m2, m3 = st.columns(3)
                m1.metric("This segment", f"{outcome.get('delta_pct', 0):+.1f}%")
                m2.metric("Seasonal baseline",
                          f"{outcome.get('seasonal_delta_pct', 0):+.1f}%")
                m3.metric("Citywide baseline",
                          f"{outcome.get('citywide_delta_pct', 0):+.1f}%")
        if outcome or status == "monitoring":
            render_outcome_chart(case, expanded=True)

        if case.get("interventions"):
            st.caption(
                f"Interventions recorded: {len(case['interventions'])} "
                f"(latest {str(case.get('intervention_at', ''))[:19]})"
            )

        if status == "escalated":
            st.caption(
                "Escalated — outcome found no improvement. "
                "**Reopen** to investigate again (new intervention window), "
                "or **Close case** if resolved offline."
            )
        act_cols = st.columns(3)
        with act_cols[0]:
            if status in ("investigating", "reopened"):
                if st.button("Mark actioned", key=f"act_{case['id']}",
                             use_container_width=True):
                    mark_case_actioned(case)
                    st.session_state.metrics_evaluated = False
                    st.rerun()
            elif status == "monitoring":
                if st.button("Evaluate outcome now", key=f"eval_{case['id']}",
                             use_container_width=True):
                    run_page_load_evaluation(force=True)
                    st.rerun()
            elif status in ("closed", "escalated"):
                if st.button("Reopen", key=f"reopen_{case['id']}",
                             use_container_width=True):
                    transition(case["id"], "reopened")
                    transition(case["id"], "investigating")
                    st.rerun()
        with act_cols[1]:
            try:
                from core.metrics import (
                    make_watchlist_rule, save_rule, list_rules,
                    suggest_watchlist_threshold,
                )
                suggested = suggest_watchlist_threshold(
                    anomaly.get("borough"), anomaly.get("complaint_type"))
                seg_rule = make_watchlist_rule(
                    anomaly.get("borough"), anomaly.get("complaint_type"),
                    threshold_pct=suggested)
                already = any(r["id"] == seg_rule["id"] for r in list_rules())
                if not already and st.button(
                    f"Watch this segment (+{suggested:g}%)",
                    key=f"watch_{case['id']}",
                    use_container_width=True,
                    help=f"Threshold from recent volatility (1.5× stdev), "
                         f"suggested +{suggested}%",
                ):
                    save_rule(seg_rule)
                    st.session_state.metrics_evaluated = False
                    st.rerun()
            except Exception:
                pass
        with act_cols[2]:
            if status == "investigating":
                if st.button("Close (no action)", key=f"close_{case['id']}",
                             use_container_width=True):
                    transition(case["id"], "closed")
                    st.rerun()
            elif status == "escalated":
                if st.button("Close case", key=f"close_{case['id']}",
                             use_container_width=True):
                    transition(case["id"], "closed")
                    st.rerun()
