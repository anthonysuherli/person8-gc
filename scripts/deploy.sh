#!/usr/bin/env bash
# Deploy person8 to Cloud Run from source (Cloud Build builds the Dockerfile).
#
# Prereqs (one-time):
#   1. gcloud auth login
#   2. gcloud config set project <PROJECT_ID>   (or set GOOGLE_CLOUD_PROJECT in .env)
#   3. A filled .env next to this repo root (copy .env.example)
#
# Usage: scripts/deploy.sh
set -euo pipefail

cd "$(dirname "$0")/.."

[ -f .env ] || { echo "ERROR: no .env at repo root — copy .env.example and fill it."; exit 1; }
set -a; source .env; set +a

: "${GOOGLE_CLOUD_PROJECT:?set GOOGLE_CLOUD_PROJECT in .env}"
# Two different locations: Gemini 3.x previews serve ONLY from the global
# endpoint (regional => 404), while Cloud Run needs a real region.
: "${GOOGLE_CLOUD_LOCATION:=global}"
: "${CLOUD_RUN_REGION:=us-central1}"

# Elastic creds may lag the first deploy (URL-up-first): warn loudly, deploy
# anyway, and re-run this script once they're filled to update the service.
if [ -z "${ELASTIC_MCP_URL:-}" ] || [ -z "${ELASTICSEARCH_URL:-}" ]; then
  echo "WARNING: Elastic env vars are not all set — the agent will be live but"
  echo "         ungrounded until you fill ELASTIC_* in .env and re-run this script."
fi

GCLOUD="${GCLOUD:-gcloud}"

echo "==> Enabling required APIs (idempotent)"
"$GCLOUD" services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com aiplatform.googleapis.com \
  --project "$GOOGLE_CLOUD_PROJECT"

# Env for the service. Secrets ride --set-env-vars for hackathon speed; move to
# Secret Manager if this outlives the demo. ^@^ makes '@' the list separator so
# values may contain commas.
ENV_VARS="GOOGLE_GENAI_USE_VERTEXAI=TRUE"
ENV_VARS+="@GOOGLE_CLOUD_PROJECT=${GOOGLE_CLOUD_PROJECT}"
ENV_VARS+="@GOOGLE_CLOUD_LOCATION=${GOOGLE_CLOUD_LOCATION}"
ENV_VARS+="@PERSON8_MODEL=${PERSON8_MODEL:-gemini-3.1-pro-preview}"
# if/fi (not `[ ] &&`): a false condition under `set -e` would abort the script
for var in ELASTIC_MCP_URL ELASTIC_API_KEY ELASTICSEARCH_URL ELASTICSEARCH_API_KEY \
           PERSON8_SESSION_SERVICE_URI \
           PERSON8_ENRICH_ENABLED PERSON8_ENRICH_SIGNIFICANCE \
           PERSON8_ENRICH_MAX_NODES PERSON8_ENRICH_MAX_DEPTH \
           PERSON8_ENRICH_RESEARCH_MODEL; do
  if [ -n "${!var:-}" ]; then ENV_VARS+="@${var}=${!var}"; fi
done

echo "==> Deploying person8 to Cloud Run (${CLOUD_RUN_REGION})"
"$GCLOUD" run deploy person8 \
  --source . \
  --project "$GOOGLE_CLOUD_PROJECT" \
  --region "$CLOUD_RUN_REGION" \
  --allow-unauthenticated \
  --memory 1Gi \
  --set-env-vars "^@^${ENV_VARS}"

echo "==> Done. Service URL:"
"$GCLOUD" run services describe person8 --project "$GOOGLE_CLOUD_PROJECT" \
  --region "$CLOUD_RUN_REGION" --format 'value(status.url)'
