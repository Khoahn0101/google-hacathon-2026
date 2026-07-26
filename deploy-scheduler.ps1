# Deploy Cloud Run Job + hourly Scheduler for Action Loop evaluation.
# Prerequisite: citymind Cloud Run *service* already deployed (same source image).
# Usage:  .\deploy-scheduler.ps1

$ErrorActionPreference = "Continue"

$PROJECT = "project-bb051ea7-63d5-479f-a5c"
$REGION = "us-central1"
$JOB = "citymind-evaluate"
$SCHEDULER = "citymind-evaluate-hourly"

Write-Host "Building/updating Cloud Run Job $JOB from source..."
gcloud run jobs deploy $JOB `
  --source . `
  --project $PROJECT `
  --region $REGION `
  --memory 1Gi `
  --task-timeout 15m `
  --max-retries 1 `
  --set-env-vars="GOOGLE_GENAI_USE_VERTEXAI=TRUE,GOOGLE_CLOUD_PROJECT=$PROJECT,GOOGLE_CLOUD_LOCATION=$REGION,BQ_DATASET=citymind,USE_FALLBACK=false" `
  --command=python `
  --args="-m,jobs.evaluate"

if ($LASTEXITCODE -ne 0) {
  Write-Error "Cloud Run Job deploy failed with exit $LASTEXITCODE"
  exit $LASTEXITCODE
}

# Scheduler needs a service account that can run the job.
$PROJECT_NUMBER = (gcloud projects describe $PROJECT --format="value(projectNumber)")
$SA = "$PROJECT_NUMBER-compute@developer.gserviceaccount.com"
$JOB_URI = "https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT}/jobs/${JOB}:run"

Write-Host "Granting $SA roles/run.developer (invoke Cloud Run Jobs)..."
gcloud projects add-iam-policy-binding $PROJECT `
  --member="serviceAccount:$SA" `
  --role="roles/run.developer" `
  --condition=None `
  --quiet 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Host "IAM bind may already exist or need elevated rights - continuing."
}

Write-Host "Ensuring Cloud Scheduler job $SCHEDULER (hourly)..."
gcloud scheduler jobs describe $SCHEDULER --location=$REGION --project=$PROJECT 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) {
  gcloud scheduler jobs update http $SCHEDULER `
    --location=$REGION `
    --project=$PROJECT `
    --schedule="0 * * * *" `
    --uri=$JOB_URI `
    --http-method=POST `
    --oauth-service-account-email=$SA `
    --oauth-token-scope="https://www.googleapis.com/auth/cloud-platform"
} else {
  gcloud scheduler jobs create http $SCHEDULER `
    --location=$REGION `
    --project=$PROJECT `
    --schedule="0 * * * *" `
    --time-zone="America/New_York" `
    --uri=$JOB_URI `
    --http-method=POST `
    --oauth-service-account-email=$SA `
    --oauth-token-scope="https://www.googleapis.com/auth/cloud-platform"
}

Write-Host ""
Write-Host "Done. Verify:"
Write-Host "  Local:  python -m jobs.evaluate"
Write-Host "  Manual: gcloud run jobs execute $JOB --region $REGION --project $PROJECT"
Write-Host "  List:   gcloud run jobs executions list --job $JOB --region $REGION --project $PROJECT"
Write-Host "  Cron:   gcloud scheduler jobs describe $SCHEDULER --location $REGION --project $PROJECT"
