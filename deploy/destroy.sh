#!/usr/bin/env bash
# Delete the Cloud Run service. deploy.sh brings it back.
set -euo pipefail
# shellcheck source=deploy/common.sh
source "$(dirname "$0")/common.sh"

step "Delete $SERVICE"
# A failed lookup stops the script here, rather than passing for "not deployed".
found="$(gcloud run services list --project "$PROJECT_ID" --region "$REGION" \
  --filter "metadata.name=$SERVICE" --format 'value(metadata.name)')"
if [ -n "$found" ]; then
  gcloud run services delete "$SERVICE" --project "$PROJECT_ID" --region "$REGION" --quiet
else
  echo "It isn't deployed."
fi

cat <<DONE

What remains costs cents per month: the images in Artifact Registry ($IMAGE_REPO), the secrets, and
the service accounts, budget and GitHub trust, which are free.
DONE
