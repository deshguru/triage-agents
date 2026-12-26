#!/usr/bin/env bash
# Delete the Cloud Run service. deploy.sh brings it back.
set -euo pipefail
# shellcheck source=deploy/common.sh
source "$(dirname "$0")/common.sh"

step "Delete $SERVICE"
if gcloud run services describe "$SERVICE" --project "$PROJECT_ID" --region "$REGION" \
  >/dev/null 2>&1; then
  gcloud run services delete "$SERVICE" --project "$PROJECT_ID" --region "$REGION" --quiet
else
  echo "It isn't deployed."
fi

cat <<DONE

What remains costs cents per month: the images in Artifact Registry ($IMAGE_REPO), the secrets, and
the service accounts, budget and GitHub trust, which are free.
DONE
