# First-time Cloud Run deploy for CityMind.
# Prerequisite (one time): gcloud auth login
$PROJECT = "project-bb051ea7-63d5-479f-a5c"

gcloud run deploy citymind `
  --source . `
  --project $PROJECT `
  --region us-central1 `
  --allow-unauthenticated `
  --memory 1Gi `
  --set-env-vars "GOOGLE_GENAI_USE_VERTEXAI=TRUE,GOOGLE_CLOUD_PROJECT=$PROJECT,GOOGLE_CLOUD_LOCATION=us-central1,BQ_DATASET=citymind,USE_FALLBACK=false"
