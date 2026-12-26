#!/usr/bin/env bash
# Build the image, push it, and deploy it to Cloud Run behind Google sign-in.
set -euo pipefail
# shellcheck source=deploy/common.sh
source "$(dirname "$0")/common.sh"
need ALLOWED_MEMBER
cd "$ROOT"

COMMIT="$(git rev-parse --short HEAD)"
[ -z "$(git status --porcelain)" ] || COMMIT="$COMMIT-dirty"
IMAGE="$REGION-docker.pkg.dev/$PROJECT_ID/$IMAGE_REPO/$SERVICE:$COMMIT"

step "Build and push $IMAGE"
gcloud auth configure-docker "$REGION-docker.pkg.dev" --quiet
docker build --platform linux/amd64 -t "$IMAGE" .
docker push "$IMAGE"

step "Deploy $SERVICE"
ENV_VARS="MODEL=${MODEL:-openai:gpt-6.1-terra},APP_ENV=prod,GIT_COMMIT=$COMMIT"
ENV_VARS="$ENV_VARS,MAX_RUNS_PER_HOUR=30,LANGSMITH_TRACING=true,LANGSMITH_PROJECT=docs-triage"
[ -z "${LANGSMITH_ENDPOINT:-}" ] || ENV_VARS="$ENV_VARS,LANGSMITH_ENDPOINT=$LANGSMITH_ENDPOINT"
KEYS="ANTHROPIC_API_KEY=anthropic-api-key:latest,OPENAI_API_KEY=openai-api-key:latest"
KEYS="$KEYS,LANGSMITH_API_KEY=langsmith-api-key:latest"
gcloud run deploy "$SERVICE" --project "$PROJECT_ID" --region "$REGION" --image "$IMAGE" \
  --service-account "$RUNTIME_SA" --iap --no-allow-unauthenticated \
  --min-instances 0 --max-instances 1 --timeout 300 \
  --set-env-vars "$ENV_VARS" --set-secrets "$KEYS"

step "Let the sign-in proxy call the service, and the allowed member sign in"
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format 'value(projectNumber)')"
gcloud run services add-iam-policy-binding "$SERVICE" --project "$PROJECT_ID" --region "$REGION" \
  --member "serviceAccount:service-$PROJECT_NUMBER@gcp-sa-iap.iam.gserviceaccount.com" \
  --role roles/run.invoker >/dev/null
gcloud iap web add-iam-policy-binding --project "$PROJECT_ID" --region "$REGION" \
  --resource-type cloud-run --service "$SERVICE" \
  --member "$ALLOWED_MEMBER" --role roles/iap.httpsResourceAccessor --condition None >/dev/null

step "Deployed"
gcloud run services describe "$SERVICE" --project "$PROJECT_ID" --region "$REGION" \
  --format 'value(status.url)'
