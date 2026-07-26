# CityMind

AI-powered community decision intelligence for NYC 311 service data. Ask questions in plain English, get charts and insights, see anomaly alerts — then **act on them**: investigate cases, follow agency playbooks, and measure whether the response actually worked.

**Live demo:** https://citymind-614773925051.us-central1.run.app

## What it does

- **Chat + charts** — natural language questions become BigQuery SQL (Gemini) and interactive visualizations
- **SQL guardrails + audit** — runtime SELECT-only validation, bytes billed cap, persisted query audit log
- **Anomaly alerts** — BigQuery ML flags unusual complaint volume in the sidebar
- **14-day forecast** — ARIMA_PLUS model projects upcoming complaint volume
- **Map view** — location-based queries render an NYC density map
- **Action Loop** — investigate anomalies into cases, follow structured playbooks (incl. escalation v2), verify outcomes
- **AI email handoff** — Gemini drafts agency emails; delivery goes through a pluggable handoff provider (demo outbox today)
- **Decision brief + evidence pack** — executive summary and downloadable ZIP of drills/outcome for agency meetings

## The Action Loop

1. **Alert** — BigQuery ML detects a complaint-volume anomaly (sidebar).
2. **Investigate** — opens a case (1:1 per anomaly) and runs templated BigQuery drills: top ZIPs, hour-of-day, agencies, peer volume, resolution hours, repeat addresses.
3. **Playbook** — JSON playbook matches the complaint type (noise, parking, heat, missed collection, rodent, water leak, street condition, …) with checklist + **escalation** block for no-improvement verdicts.
4. **Mark actioned** — records an intervention; case moves to monitoring; outcome rule is created (re-action after escalate shifts the window).
5. **Outcome check** — segment delta must beat seasonal + citywide baselines. Verdicts: *improved* (close), *no_improvement* (escalate), *insufficient_data* (stay monitoring, shown loudly).

Case state machine: `open → investigating → actioned → monitoring → closed`, plus `escalated` / `reopened`.

## Tech stack

Streamlit · Google ADK · Gemini 2.5 Flash (Vertex AI) · BigQuery · BigQuery ML (ARIMA_PLUS) · Firestore (cases, watchlists, outcomes, sql_audit, outbox) · Cloud Run · Cloud Scheduler (optional eval job)

## Run locally

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
```

Create a `.env` file:

```
GOOGLE_GENAI_USE_VERTEXAI=TRUE
GOOGLE_CLOUD_PROJECT=your-gcp-project-id
GOOGLE_CLOUD_LOCATION=us-central1
BQ_DATASET=citymind
USE_FALLBACK=false
```

```bash
gcloud auth application-default login
streamlit run app.py
```

Open http://localhost:8501

## Offline demo mode

Set `USE_FALLBACK=true` in `.env` to run with canned data — no GCP calls needed. The sidebar banner shows **DEMO**.

## Data modes (sidebar banner)

| Mode | When | Behavior |
|------|------|----------|
| **LIVE** | `USE_FALLBACK=false` and GCP loaders succeed | Real BigQuery / BQML (still a frozen 311 snapshot through Nov 2021) |
| **DEMO** | `USE_FALLBACK=true` | Intentional canned data from `data/fallback/` |
| **DEGRADED** | `USE_FALLBACK=false` but a loader fails | Errors surfaced; **no unlabeled canned KPIs/anomalies/forecast**. Canned KPI totals (~147k) must never appear as if live (~254k). |

Soft fallbacks (static suggestion chips, template email when Gemini fails) stay labeled and do not flip the banner to Live.

## Data note

Uses the public NYC 311 dataset (`bigquery-public-data.new_york_311`). The snapshot runs through **November 2021**, so relative date logic is anchored to that end date. Live ingest (311 API → Pub/Sub → BigQuery) is a planned next step.

## Honest limitations

- **Frozen dataset** — public snapshot ends Nov 2021; no live ingest yet.
- **Shared demo state** — one Firestore, no auth; visitors share cases. Use *Reset demo data* for a clean slate. Chat context is isolated per browser session.
- **Handoff is a stub** — `core/handoff.py` ships `DemoOutboxProvider` only. Swap `get_provider()` for SendGrid / ServiceNow / Open311 later without changing the draft path.
- **Evaluation** — page-load / “Re-evaluate now” still work for interactive demos; production out-of-band path is `python -m jobs.evaluate` via Cloud Run Job + Cloud Scheduler (`deploy-scheduler.ps1`).

## Handoff provider swap-in

```python
# core/handoff.py
from core.handoff import set_provider, HandoffProvider

class SendGridProvider:  # implement send() / list_sent()
    ...

set_provider(SendGridProvider())  # replaces DemoOutboxProvider
```

Drafting stays in `core.email_agent`; only delivery changes.

## Deploy to Cloud Run

```powershell
gcloud auth login
.\deploy.ps1
.\deploy-scheduler.ps1   # Cloud Run Job + hourly Scheduler for outcome/watchlist eval
```

### Scheduled evaluation ops

1. Deploy the Streamlit service first (`.\deploy.ps1`), then `.\deploy-scheduler.ps1`.
2. Script grants the default compute SA permission to run the Job, then creates/updates `citymind-evaluate-hourly` (`0 * * * *`, America/New_York).
3. Local check: `python -m jobs.evaluate` (prints JSON `{"ok": true, "results": N, "transitions": [...]}`).
4. Manual cloud run:
   ```powershell
   gcloud run jobs execute citymind-evaluate --region us-central1 --project project-bb051ea7-63d5-479f-a5c
   gcloud run jobs executions list --job citymind-evaluate --region us-central1
   ```

Service account needs: `roles/aiplatform.user`, `roles/bigquery.jobUser`, `roles/bigquery.dataViewer`, `roles/datastore.user`. Scheduler invocation SA needs `roles/run.developer` (granted by `deploy-scheduler.ps1`).

## Project structure

```
app.py              Thin Streamlit shell
ui/                 sidebar, chat, cases, viz, brief_panel, action_loop helpers
core/               Agent, NL-to-SQL, sql_guard, sql_audit, data_mode, BigQuery, anomalies,
                    forecast, brief, cases, investigate, playbook, metrics,
                    email_agent, handoff, evidence, firestore client
jobs/evaluate.py    Cloud Scheduler / Run Job entrypoint
data/playbooks/     Structured JSON response playbooks
data/fallback/      Offline demo data
tests/              Pipeline, action-loop, sql_guard, golden NL-to-SQL, UI smoke tests
```
