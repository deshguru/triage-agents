# 0004: gcloud scripts before Terraform

## Context

The deployment is one Cloud Run service and a handful of resources that are created once: an image
registry, service accounts, secrets, and the trust between GitHub Actions and Google Cloud.

## Decision

Use shell scripts that call `gcloud`: one for setup, one to deploy, one to destroy. The same scripts
run on a laptop and in GitHub Actions.

## Consequences

- Every step is a visible command that the deployment guide can explain.
- There's no extra language to learn, and no state bucket that has to exist first.
- The scripts must check for existing resources themselves, so that they're safe to run again.
- Nothing detects manual changes in the console. Terraform becomes worth its cost when there are
  several agents to deploy, so it's on the [roadmap](../roadmap.md).
