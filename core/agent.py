import os
import json
from dotenv import load_dotenv

load_dotenv()

from google.adk.agents import Agent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types as genai_types

from .bq_client import run_query
from .nl_to_sql import generate_sql
from .anomaly import get_anomalies as fetch_anomalies
from .brief import generate_brief as create_brief
from .sql_guard import SqlGuardError


# Captures the rows from the most recent query_data call so the UI can render
# a chart without re-running Gemini + BigQuery a second time.
_last_query_result: dict = {}


def get_last_query_result() -> dict:
    return _last_query_result


def clear_last_query_result() -> None:
    global _last_query_result
    _last_query_result = {}


def query_data(question: str) -> str:
    '''Query the NYC 311 service request dataset using natural language. Returns JSON with sql and rows.'''
    global _last_query_result
    from .sql_audit import log_sql_audit

    sql = ""
    try:
        sql = generate_sql(question)
        rows = run_query(sql)
        sql = run_query.last_sql or sql
        _last_query_result = {'sql': sql, 'rows': rows, 'question': question}
        log_sql_audit(
            question=question,
            sql=sql,
            row_count=len(rows),
            bytes_billed=run_query.last_bytes_billed,
            ok=True,
            source="agent",
        )
        return json.dumps({'sql': sql, 'rows': rows[:50], 'total_rows': len(rows)}, default=str)
    except SqlGuardError as e:
        log_sql_audit(question=question, sql=sql, ok=False, error=str(e), source="agent")
        return json.dumps({'error': f'SQL blocked by guardrails: {e}', 'sql': sql, 'rows': []})
    except Exception as e:
        log_sql_audit(question=question, sql=sql, ok=False, error=str(e), source="agent")
        return json.dumps({'error': str(e), 'sql': sql or '', 'rows': []})


def get_anomalies_tool() -> str:
    '''Retrieve current statistical anomalies detected by BigQuery ML in NYC 311 data.'''
    try:
        anomalies = fetch_anomalies()
        return json.dumps({'anomalies': anomalies, 'count': len(anomalies)})
    except Exception as e:
        return json.dumps({'error': str(e), 'anomalies': []})


def generate_brief_tool(context_summary: str) -> str:
    '''Generate a professional Executive Decision Brief from current session context and anomalies.'''
    try:
        anomalies = fetch_anomalies()
        from .bq_client import get_kpis
        kpis = get_kpis()
        chat_history = [{'question': context_summary, 'answer_summary': 'Session context provided'}]
        return create_brief(chat_history, anomalies, kpis)
    except Exception as e:
        return f'Error generating brief: {e}'


def investigate_anomaly_tool(anomaly_id: str) -> str:
    '''Open an investigation case for a detected anomaly (by its id, e.g. "anomaly_000").
    Runs drill-down queries (top ZIPs, hour-of-day, agencies) and matches the response playbook.'''
    try:
        from .cases import upsert_case, transition, save_case_fields
        from .investigate import run_drills, summarize_drills
        from .playbook import match_playbook

        anomalies = fetch_anomalies()
        anomaly = next((a for a in anomalies if a.get('id') == anomaly_id), None)
        if anomaly is None:
            return json.dumps({'error': f'Anomaly {anomaly_id} not found',
                               'available': [a.get('id') for a in anomalies]})

        case = upsert_case(anomaly)
        if case.get('status') == 'open':
            case = transition(case['id'], 'investigating')
        drills = run_drills(anomaly)
        playbook = match_playbook(anomaly.get('complaint_type', ''))
        save_case_fields(case['id'], {'drills': drills, 'playbook_id': playbook.get('id')})
        summary = summarize_drills(anomaly, drills)
        return json.dumps({
            'case_id': case['id'],
            'status': 'investigating',
            'drill_summary': summary,
            'playbook': playbook.get('title'),
            'owner_agency': playbook.get('owner_agency'),
            'recommended_steps': [s.get('text') for s in playbook.get('steps', [])[:3]],
        }, default=str)
    except Exception as e:
        return json.dumps({'error': str(e)})


def send_agency_email(case_id: str) -> str:
    '''Draft (with Gemini) and send the agency handoff email for an investigation
    case to the demo outbox. Use when the user asks to email, notify, or hand off
    a case to the responsible agency. Requires the case_id returned by
    investigate_anomaly_tool.'''
    try:
        from .cases import get_case
        from .playbook import match_playbook
        from .email_agent import draft_email
        from .handoff import get_provider

        case = get_case(case_id)
        if not case:
            return json.dumps({'error': f'Case not found: {case_id}'})
        playbook = match_playbook(case.get('anomaly', {}).get('complaint_type', ''))
        email = draft_email(case, playbook)
        record = get_provider().send(case_id, email)
        return json.dumps({
            'status': record['status'],
            'to': record['to'],
            'subject': record['subject'],
            'body_preview': record['body'][:300],
            'note': 'Demo outbox only — no real email was delivered.',
        })
    except Exception as e:
        return json.dumps({'error': str(e)})


def get_playbook(complaint_type: str) -> str:
    '''Get the response playbook (owner agency, SLA, action steps) for a complaint type.'''
    try:
        from .playbook import match_playbook
        pb = match_playbook(complaint_type)
        return json.dumps({
            'id': pb.get('id'),
            'title': pb.get('title'),
            'owner_agency': pb.get('owner_agency'),
            'sla_hint': pb.get('sla_hint'),
            'steps': pb.get('steps', []),
            'escalation': pb.get('escalation'),
        })
    except Exception as e:
        return json.dumps({'error': str(e)})


citymind_agent = Agent(
    name='citymind_agent',
    model='gemini-2.5-flash',
    description='CityMind Community Intelligence Copilot for NYC 311 service data analysis.',
    instruction='''
You are CityMind, an AI decision intelligence copilot for New York City stakeholders.
Help city officials understand community service data using your tools:

1. query_data(question): Query the live NYC 311 dataset with natural language.
2. get_anomalies_tool(): Retrieve active statistical anomalies from BigQuery ML.
3. generate_brief_tool(context_summary): Create an Executive Decision Brief.
4. investigate_anomaly_tool(anomaly_id): Open an investigation case for an anomaly
   (drill-downs + response playbook). Use when the user asks to investigate,
   look into, or dig into an alert/anomaly.
5. get_playbook(complaint_type): Get the agency response playbook (owner, SLA,
   action steps) for a complaint type. Use when the user asks what to do about
   a complaint category.
6. send_agency_email(case_id): Draft and send the agency handoff email for an
   open case (demo outbox — no real delivery). Use when the user asks to email,
   notify, or hand off a case. Always tell the user it went to the demo outbox.

IMPORTANT: When the user asks a follow-up question (e.g. "what about Queens?",
"and for noise only?", "show that as a trend"), ALWAYS rewrite it into a fully
self-contained question using the conversation history before calling
query_data. Example: after "Which boroughs had the most complaints last month?",
the follow-up "what about just noise?" must become
query_data("Which boroughs had the most noise complaints last month?").

MAPS: The dashboard automatically renders an interactive map whenever query
results contain latitude/longitude columns. When the user asks to map or locate
complaints ("map noise complaints", "where are the rat complaints"), call
query_data with the question as-is — the SQL layer will select coordinates.
Then answer briefly, e.g. "I've plotted the incident locations on the map —
see the visualization panel." NEVER say you cannot generate a map.

Always be concise and data-driven. Summarize key insights in 1-2 sentences before details.
Format numbers with commas.
''',
    tools=[query_data, get_anomalies_tool, generate_brief_tool,
           investigate_anomaly_tool, get_playbook, send_agency_email],
)

_session_service = InMemorySessionService()
_runner = Runner(agent=citymind_agent, app_name='citymind', session_service=_session_service)
# Per-browser sessions keyed by user_id (Streamlit session UUID). Avoids
# mixing chat context across Cloud Run visitors who share this process.
_sessions: dict[str, object] = {}


def _get_session(user_id: str):
    if user_id not in _sessions:
        _sessions[user_id] = _session_service.create_session_sync(
            app_name='citymind', user_id=user_id)
    return _sessions[user_id]


def ask_agent(user_message: str, user_id: str = 'dashboard_user') -> str:
    """Run the agent for a specific browser/user session."""
    session = _get_session(user_id)
    content = genai_types.Content(role='user', parts=[genai_types.Part(text=user_message)])
    final_text = ''
    error_text = ''
    try:
        for event in _runner.run(
            user_id=user_id, session_id=session.id, new_message=content
        ):
            if getattr(event, 'error_message', None):
                error_text = event.error_message
            if event.is_final_response():
                if event.content and event.content.parts:
                    for part in event.content.parts:
                        if part.text:
                            final_text += part.text
    except Exception as e:
        error_text = str(e)

    if final_text:
        return final_text
    if error_text:
        return f'The AI backend returned an error: {error_text}'
    return 'I processed your request but have no additional text to show.'
