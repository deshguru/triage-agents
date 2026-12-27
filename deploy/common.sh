# Names and helpers shared by the deploy scripts. Sourced, not run.
# shellcheck shell=bash disable=SC2034

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Fill in whatever the environment doesn't already set from deploy/.env.deploy: NAME=value lines, with
# optional quotes around the value. The file is only read, never run.
if [ -f "$ROOT/deploy/.env.deploy" ]; then
  while IFS= read -r line || [ -n "$line" ]; do # the last line may lack a line break
    line="${line%$'\r'}"
    case "$line" in \#*) continue ;; *=*) ;; *) continue ;; esac
    name="${line%%=*}"
    value="${line#*=}"
    case "$value" in \"*\" | \'*\') value="${value:1:${#value}-2}" ;; esac
    [ -n "${!name:-}" ] || export "$name=$value"
  done <"$ROOT/deploy/.env.deploy"
fi

export CLOUDSDK_CORE_DISABLE_PROMPTS=1

SERVICE=docs-triage
IMAGE_REPO=triage-agents
RUNTIME_SA_NAME=docs-triage-run
DEPLOYER_SA_NAME=triage-deployer
SECRETS="anthropic-api-key openai-api-key langsmith-api-key"
WIF_POOL=github
WIF_PROVIDER=github-actions

step() { printf '\n==> %s\n' "$*"; }

need() {
  local name
  for name in "$@"; do
    if [ -z "${!name:-}" ]; then
      echo "Set $name in the environment or in deploy/.env.deploy" >&2
      exit 1
    fi
  done
}

# Service accounts take a few seconds to become visible to IAM.
retry() {
  local attempt
  for attempt in 1 2 3 4 5; do
    "$@" >/dev/null && return
    [ "$attempt" = 5 ] || sleep 5
  done
  return 1
}

need PROJECT_ID REGION
RUNTIME_SA="$RUNTIME_SA_NAME@$PROJECT_ID.iam.gserviceaccount.com"
DEPLOYER_SA="$DEPLOYER_SA_NAME@$PROJECT_ID.iam.gserviceaccount.com"
