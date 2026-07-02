import os, json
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
    try:
        sql = generate_sql(question)
        rows = run_query(sql)
        _last_query_result = {'sql': sql, 'rows': rows, 'question': question}
        return json.dumps({'sql': sql, 'rows': rows[:50], 'total_rows': len(rows)}, default=str)
    except Exception as e:
        return json.dumps({'error': str(e), 'sql': '', 'rows': []})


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


citymind_agent = Agent(
    name='citymind_agent',
    model='gemini-2.5-flash',
    description='CityMind Community Intelligence Copilot for NYC 311 service data analysis.',
    instruction='''
You are CityMind, an AI decision intelligence copilot for New York City stakeholders.
Help city officials understand community service data using your three tools:

1. query_data(question): Query the live NYC 311 dataset with natural language.
2. get_anomalies_tool(): Retrieve active statistical anomalies from BigQuery ML.
3. generate_brief_tool(context_summary): Create an Executive Decision Brief.

Always be concise and data-driven. Summarize key insights in 1-2 sentences before details.
Format numbers with commas.
''',
    tools=[query_data, get_anomalies_tool, generate_brief_tool],
)

_session_service = InMemorySessionService()
_session = _session_service.create_session_sync(app_name='citymind', user_id='dashboard_user')
_runner = Runner(agent=citymind_agent, app_name='citymind', session_service=_session_service)


def ask_agent(user_message: str) -> str:
    content = genai_types.Content(role='user', parts=[genai_types.Part(text=user_message)])
    final_text = ''
    for event in _runner.run(user_id='dashboard_user', session_id=_session.id, new_message=content):
        if event.is_final_response():
            if event.content and event.content.parts:
                for part in event.content.parts:
                    if part.text:
                        final_text += part.text
    return final_text or 'I processed your request but have no additional text to show.'
