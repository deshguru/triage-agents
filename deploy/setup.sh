#!/usr/bin/env bash
# One-time setup of the Google Cloud project. Safe to run again: it creates what's
# missing, and applies a changed repository, user or budget amount.
set -euo pipefail
# shellcheck source=deploy/common.sh
source "$(dirname "$0")/common.sh"
need BILLING_ACCOUNT GITHUB_REPO GITHUB_USER

step "Enable the APIs"
gcloud services enable --project "$PROJECT_ID" \
  run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com \
  iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com \
  iap.googleapis.com billingbudgets.googleapis.com
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format 'value(projectNumber)')"

step "Image registry: $IMAGE_REPO"
gcloud artifacts repositories describe "$IMAGE_REPO" \
  --project "$PROJECT_ID" --location "$REGION" >/dev/null 2>&1 ||
  gcloud artifacts repositories create "$IMAGE_REPO" \
    --project "$PROJECT_ID" --location "$REGION" --repository-format docker

step "Service accounts: $RUNTIME_SA_NAME (runs the app), $DEPLOYER_SA_NAME (GitHub Actions)"
for name in "$RUNTIME_SA_NAME" "$DEPLOYER_SA_NAME"; do
  gcloud iam service-accounts describe "$name@$PROJECT_ID.iam.gserviceaccount.com" \
    --project "$PROJECT_ID" >/dev/null 2>&1 ||
    gcloud iam service-accounts create "$name" --project "$PROJECT_ID"
done

step "Secrets, readable by the app only"
for secret in $SECRETS; do
  gcloud secrets describe "$secret" --project "$PROJECT_ID" >/dev/null 2>&1 ||
    gcloud secrets create "$secret" --project "$PROJECT_ID"
  retry gcloud secrets add-iam-policy-binding "$secret" --project "$PROJECT_ID" \
    --member "serviceAccount:$RUNTIME_SA" --role roles/secretmanager.secretAccessor
done

step "What GitHub Actions may do: deploy the service, push images, set who can sign in"
for role in roles/run.admin roles/iap.admin; do
  retry gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member "serviceAccount:$DEPLOYER_SA" --role "$role" --condition None
done
retry gcloud artifacts repositories add-iam-policy-binding "$IMAGE_REPO" \
  --project "$PROJECT_ID" --location "$REGION" \
  --member "serviceAccount:$DEPLOYER_SA" --role roles/artifactregistry.writer
retry gcloud iam service-accounts add-iam-policy-binding "$RUNTIME_SA" --project "$PROJECT_ID" \
  --member "serviceAccount:$DEPLOYER_SA" --role roles/iam.serviceAccountUser

step "Trust GitHub Actions, only for $GITHUB_REPO on main, started by $GITHUB_USER"
gcloud iam workload-identity-pools describe "$WIF_POOL" \
  --project "$PROJECT_ID" --location global >/dev/null 2>&1 ||
  gcloud iam workload-identity-pools create "$WIF_POOL" --project "$PROJECT_ID" --location global
CONDITION="assertion.repository == '$GITHUB_REPO' && assertion.ref == 'refs/heads/main'"
CONDITION="$CONDITION && assertion.actor == '$GITHUB_USER'"
provider_command=create-oidc
if gcloud iam workload-identity-pools providers describe "$WIF_PROVIDER" --project "$PROJECT_ID" \
  --location global --workload-identity-pool "$WIF_POOL" >/dev/null 2>&1; then
  provider_command=update-oidc # the repository or the user may have changed
fi
gcloud iam workload-identity-pools providers "$provider_command" "$WIF_PROVIDER" \
  --project "$PROJECT_ID" --location global --workload-identity-pool "$WIF_POOL" \
  --issuer-uri https://token.actions.githubusercontent.com \
  --attribute-mapping "google.subject=assertion.sub,attribute.repository=assertion.repository" \
  --attribute-condition "$CONDITION"
POOL_PATH="projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/$WIF_POOL"
retry gcloud iam service-accounts add-iam-policy-binding "$DEPLOYER_SA" --project "$PROJECT_ID" \
  --role roles/iam.workloadIdentityUser \
  --member "principalSet://iam.googleapis.com/$POOL_PATH/attribute.repository/$GITHUB_REPO"

step "Budget alert (it warns, it doesn't stop spending)"
BUDGET_NAME="triage-agents ($PROJECT_ID)"
budgets="$(gcloud billing budgets list --billing-account "$BILLING_ACCOUNT" \
  --billing-project "$PROJECT_ID" --format 'value(name,displayName)')" # separated by a tab
budget="$(awk -F '\t' -v name="$BUDGET_NAME" '$2 == name { print $1; exit }' <<<"$budgets")"
if [ -n "$budget" ]; then
  gcloud billing budgets update "$budget" --billing-project "$PROJECT_ID" \
    --budget-amount "${BUDGET_AMOUNT:-10}" >/dev/null
  echo "Set to ${BUDGET_AMOUNT:-10}."
else
  gcloud billing budgets create --billing-account "$BILLING_ACCOUNT" \
    --billing-project "$PROJECT_ID" --display-name "$BUDGET_NAME" \
    --budget-amount "${BUDGET_AMOUNT:-10}" --filter-projects "projects/$PROJECT_ID" \
    --threshold-rule percent=0.5 --threshold-rule percent=0.9 --threshold-rule percent=1.0
fi

step "Google sign-in page"
gcloud beta services identity create --service iap.googleapis.com --project "$PROJECT_ID"
if [ -n "${IAP_CLIENT_ID:-}" ] && [ -n "${IAP_CLIENT_SECRET:-}" ]; then
  settings="$(mktemp)" # mktemp files are readable by their owner only
  trap 'rm -f "$settings"' EXIT
  printf '{"access_settings":{"oauth_settings":{"client_id":"%s","client_secret":"%s"}}}\n' \
    "$IAP_CLIENT_ID" "$IAP_CLIENT_SECRET" >"$settings"
  gcloud iap settings set "$settings" --project "$PROJECT_ID" >/dev/null
  echo "OAuth client set for the project."
else
  echo "No OAuth client given. A project without an organization needs one: let the console generate"
  echo "it, or create one and set IAP_CLIENT_ID and IAP_CLIENT_SECRET (see docs/deploy-guide.md)."
fi

cat <<DONE

Setup is done. Next, add the secret values. Run each command, paste the key (it isn't shown), and
press Enter:

$(for secret in $SECRETS; do
  echo "  read -rs KEY && printf %s \"\$KEY\" | gcloud secrets versions add $secret --project $PROJECT_ID --data-file=-"
done)

For GitHub Actions, set these repository secrets (GitHub hides secrets in its logs):

  GCP_PROJECT_ID    $PROJECT_ID
  GCP_WIF_PROVIDER  $POOL_PATH/providers/$WIF_PROVIDER
  GCP_DEPLOYER_SA   $DEPLOYER_SA

and these repository variables:

  GCP_REGION        $REGION
  MODEL             ${MODEL:-openai:gpt-6.1-terra}
DONE
