# Roadmap

Every agent follows the same pattern: work out who owns an item from evidence in the systems the
department already uses, assign it, and leave an **internal note** with a suggested fix or a draft
response. A human always decides what reaches the requester. Each agent has its own prompt, tools,
data access, evals and monitoring.

Each phase gets its own design document when it starts.

## Phase 1: Documentation feedback (in progress)

Reader feedback on a docs page → product from the URL → writing team and manager from the wiki →
writer from commit history → note with a suggested fix. Built end to end and deployed on Google
Cloud. Design: [design/2026-12-26-docs-triage-agent-design.md](design/2026-12-26-docs-triage-agent-design.md)

## Phase 2: Product support tickets

- **Team:** the support team for the ticket's product.
- **Person:** whoever on that team resolved similar tickets recently.
- **New capability:** finding similar resolved tickets (embeddings over ticket history) and
  drafting a reply that cites them. Evals measure whether the right past tickets come back.
- **Handoff:** a ticket that exposes a documentation gap can open a docs feedback item.
- **Shared library:** extracted at this point, from two working agents: the tracker client, owner
  ranking, the act tools, the eval harness and the deployment scripts.

## Phase 3: IT requests

Same as Phase 2, with teams organized by IT function (hardware, email, software licences,
access). Adds a service catalog that maps request categories to teams, and a "not mine" path that
hands a ticket back when it belongs to another department.

## Phase 4: HR queries

Teams organized by people function (leave policy, onboarding, offboarding, performance,
recruitment, events). Adds **data isolation**: the HR agent runs with its own credentials, its own
data stores and its own tracing project, and no other agent can read HR data. Sensitive fields are
masked in traces.

## Later ideas

- **Workload-aware assignment:** weigh each candidate's open items in the tracker against a team
  limit set in the tracker, so the most experienced person isn't always the one assigned.
- **Feature requests:** a different workflow (find duplicates, cluster by theme, route to the
  product manager). A good test of how far the pattern stretches.
- **Terraform:** replace the deployment scripts with infrastructure as code once there are
  several agents to deploy.
- **Real integrations:** GitHub Issues or Jira as the tracker, a real wiki, a real docs repo.
- **Claude on Vertex AI:** model billing through Google Cloud and authentication with GCP
  identities instead of an API key.
- **Evals in CI:** run the eval suite on pull requests with a minimum score per rule.
- **Online evaluators:** score production traces for the must-always rules, and log triager
  reassignments as feedback.
- **Persistent storage** in production, for a real deployment rather than a demo.
