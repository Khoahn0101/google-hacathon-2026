# CityMind

AI-powered community decision intelligence for NYC 311 service data. Ask questions in plain English, get charts and insights, see anomaly alerts, and generate an executive brief — powered by Google Cloud.

**Live demo:** https://citymind-614773925051.us-central1.run.app

## What it does

- **Chat + charts** — natural language questions become BigQuery SQL (Gemini) and interactive visualizations
- **Anomaly alerts** — BigQuery ML flags unusual complaint volume in the sidebar
- **14-day forecast** — ARIMA_PLUS model projects upcoming complaint volume
- **Map view** — location-based queries render an NYC density map
- **Decision brief** — one-click executive summary from session data and alerts

## Tech stack

Streamlit · Google ADK · Gemini 2.5 Flash (Vertex AI) · BigQuery · BigQuery ML · Cloud Run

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

Authenticate and start:

```bash
gcloud auth application-default login
streamlit run app.py
```

Open http://localhost:8501

## Offline demo mode

Set `USE_FALLBACK=true` in `.env` to run with canned data — no GCP calls needed.

## Data note

Uses the public NYC 311 dataset (`bigquery-public-data.new_york_311`). The snapshot runs through **November 2021**, so "last 30 days" means the latest 30 days of available data, not today.

## Deploy to Cloud Run

```powershell
gcloud auth login
.\deploy.ps1
```

## Project structure

```
app.py              Streamlit UI
core/               Agent, NL-to-SQL, BigQuery, anomalies, forecast, brief
prompts/            SQL system prompt
data/fallback/      Offline demo data
tests/              Pipeline and integration tests
```
