# Docs Triage Agent (Phase 1): Design

Date: 2026-12-26
Status: Draft for review

## 1. Intent and why

Product engineering organizations run several triage queues: reader feedback on documentation,
product support tickets, IT requests, HR queries. Each queue has a person who reads every new
item, works out who should own it, and writes down what needs to happen. The pattern is the same
everywhere. The rules, systems and data are different in each department.

`triage-agents` is a template for automating that work with one AI agent per department. Each
agent works out who owns an item, assigns it, and leaves an internal note that suggests the fix
or a draft response. A human always stays in the loop: the agent never writes to the person who
raised the item.

This document covers **Phase 1 only: the documentation feedback agent**, built end to end and
deployed to Google Cloud. The other agents are outlined in [roadmap.md](../roadmap.md) and get
their own design when their phase starts.

The repo serves two purposes:

1. **A reusable template.** Anyone can read how a triage agent is designed, tested and run in
   production, and adapt it to their own queue.
2. **A worked example of taking an agent from laptop to production**: containerized, deployed,
   secured, observable, with evals that catch regressions.

## 2. The situation this design assumes

The design follows from these constraints. Another company might not have them, and then the
right solution could be different, possibly without an agent at all.

- **The docs portal sends very little.** Each piece of reader feedback carries only the **page
  URL**, the **submitter's email**, a **thumbs up or down**, and the **comment text**. No product,
  no category.
- **One backlog.** The tracker has a single documentation backlog for the whole technical
  documentation group. Every feedback item lands there, unassigned.
- **Writers are organized by product.** Each writing team covers one or more products and has a
  manager. The team wiki lists, for every product, the team and the writers who cover it. The wiki
  is maintained by hand, so the product list is complete but the people on it can be out of date.
- **Ownership is spread across systems.** Who actually maintains a page is visible only in the
  docs repo's commit history. Who is active, and who is a writer, is in the tracker. Who covers a
  product, and who the current triager is, is on the wiki. No single system has the answer.
- **One person triages.** A writer on a quarterly rotation reads every new item each morning,
  closes praise, and reassigns the rest.

If the portal captured the product and the tracker had a backlog per team, simple routing rules
could replace much of this. Here, the owner has to be inferred from evidence in several systems
that sometimes disagree, and a useful note needs someone to read the page and the comment. That
is the agent's job.

## 3. Goals, non-goals, anti-goals

**Goals**

- A **plain LangChain agent** (`create_agent`, real LLM calls) that triages a documentation
  feedback item end to end against mock systems for a fictional company, **Acme**.
- **Owner selection from evidence:** the page's product (from the URL) and the wiki give the
  writing team and manager; commit history ranks the writers; the tracker says who can be
  assigned. Disagreements are explained, not hidden.
- An **internal note** on every triaged item: for doc issues, a concrete suggested fix; for
  praise, a thank-you to the writer and manager, then the item is closed.
- Two safety behaviours: the agent **only triages new, unassigned items**, and it has an
  **analysis-only mode** that recommends an owner and changes nothing.
- A **demo web app**: an Acme docs site with a feedback widget on each page, and a triage queue
  that shows what the agent did and links to the trace.
- **Production on Google Cloud**: one container on Cloud Run, secrets in Secret Manager, a login
  gate, a spending cap, and manual GitHub Actions workflows to **deploy** and **destroy** it.
  Nothing billable keeps running when it's torn down.
- **Evals in LangSmith**: a dataset of scenario cases with code checks and an LLM judge, a recorded
  baseline, a planted-regression demo, and replay from traces.
- **Documentation a stranger can follow**: README, a deployment guide from a new GCP project to a
  running URL, decision records, and the roadmap.

**Non-goals**

- Any code for the support, IT or HR agents. They're described in the roadmap only.
- A shared library across agents. That's extracted in Phase 2, when a second agent shows which
  parts are really common.
- Workload-aware assignment. See the roadmap.
- Real integrations with a tracker, git host, wiki or docs site. Every system is a mock behind an
  interface shaped like a real API.
- A persistent database in production. Mock data is rebuilt on every container start.
- High availability, autoscaling or multi-user access. One instance, one user.
- Running evals in CI. CI runs the offline tests only; evals are run by hand because of cost.

**Anti-goals** (failure even if it technically works)

- The agent writes to the reader, or to anyone outside the tracker. All writes are internal.
- A URL that's reachable without login, or an LLM bill that can grow without a limit.
- Secrets in the repo, in container images or in logs.
- Deployment steps that only work on the author's machine.
- Business logic hidden in the prompt where it should be code. Ranking and eligibility are
  deterministic Python; the model's job is judgment and writing.
- Mocks that look like toys. Data should feel like a real company's docs team.

## 4. Constraints

- Python ≥ 3.11 with **uv**. Latest releases of `langchain`, `langgraph`, `langchain-anthropic`,
  `langchain-openai`, `langsmith`, `fastapi`.
- Model from a `MODEL` env var holding a LangChain `provider:model` string. Default
  `anthropic:claude-sonnet-5-5`; an `openai:...` value must also work.
- Standard env var names: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `LANGSMITH_API_KEY`,
  `LANGSMITH_TRACING`, `LANGSMITH_PROJECT`. `.env.example` with placeholders only.
- LangSmith on the free Developer plan, for tracing and evals only. Not used for hosting.
- Google Cloud on a personal account with no organization. Deployment must fit a small personal
  budget: scale to zero, no always-on database or load balancer.
- All people are fictional. Staff use `@acme.example`; readers use other `.example` domains.

## 5. Approaches considered

### 5.1 Agent framework: plain agent vs Deep Agents

Both were run during development on the same tools and prompt. On the same scenario, the Deep
Agents build never wrote a plan, never used its virtual filesystem and never delegated to a
subagent, yet used about 58% more input tokens (60.3K vs 38.2K) and took 65% longer (17.4s vs
10.5s) for the same outcome. Triage is a short, bounded workflow, so the extra machinery has
nothing to do. **Chosen: plain `create_agent`.** Deep Agents would be worth revisiting for
open-ended work, such as investigating an issue across many long documents.

### 5.2 Agent structure: one agent for everything vs one agent per department

- One agent that knows every queue: simple, but the prompt grows with each queue, every run pays
  for tools it doesn't use, and a change for one department can break another.
- **One agent per department (chosen):** each department owns its rules and release cadence, each
  agent can only see its own data (essential for HR), each can use a different model, and each
  has its own evals and monitoring. The cost is duplicated routing logic, solved by a shared
  library in Phase 2, and the need for a "not mine" path when a ticket lands in the wrong queue.
- A fixed pipeline with the model only classifying and writing: cheapest and most predictable,
  but it can't recover from a failed assignment or handle analysis-only requests. Phase 1 keeps
  the deterministic parts in code (ranking, eligibility) and leaves judgment to the agent, which
  gets most of a pipeline's predictability anyway.

### 5.3 Where it runs in production

- **Own web service on Cloud Run (chosen).** One container: a FastAPI app that serves the demo
  pages and an API that runs the agent in-process and streams its tool calls. Scales to zero,
  costs almost nothing idle, and the skills (containers, secrets, auth, CI/CD) carry over to any
  cloud.
- Self-hosted LangGraph agent server image: needs Postgres and Redis running all the time, which
  breaks scale-to-zero, and its self-hosting licensing has changed over time.
- Vertex AI Agent Engine: less infrastructure, but the demo site still needs hosting elsewhere,
  and it teaches Google-specific packaging rather than general production skills.

### 5.4 Infrastructure setup: scripts vs Terraform

- **`gcloud` scripts (chosen for Phase 1).** One Cloud Run service and a handful of one-time
  resources. A setup script run once, and deploy and destroy are one command each. Every step is
  visible and explained in the deploy guide.
- Terraform: the standard for larger estates (drift detection, many resources, reviewed plans),
  but here it adds a language, a state bucket that must exist first, and more concepts than the
  deployment has resources. On the roadmap as a later step.

### 5.5 Web pages: server-rendered templates vs a front-end framework

- **FastAPI with Jinja templates (chosen).** The app stays in one language with no front-end build
  step. Live streaming needs a few lines of plain JavaScript.
- React or Vue: more interactive, but a second language and a build pipeline.
- Streamlit or Gradio: fastest to build, but they look like data apps, not a docs site and a
  tracker.

## 6. The Acme world (mock data)

Acme is a fictional software company with about five products. Suggested set (builder may
rename): **Analytics, Billing, Messaging, Workflows, Data Platform**. Product names must not
resemble any real vendor's product taxonomy.

**Systems, one mock client each, each behind a `Protocol` with a docstring naming the real API
call it stands in for:**

| System | Holds | Source of truth for |
|---|---|---|
| **Tracker** (SQLite) | users (role, active, manager), the single docs backlog of feedback items, followers, comments with mentions, history | who exists, who is active, who is a writer, item state |
| **Git host** (SQLite) | commit history of the docs repo | who has worked on which page, and when |
| **Wiki** (Markdown) | the team directory: per product, the team, its manager and the writers who cover it; a "Feedback triage rotation" section naming the current triager | team and coverage, current triager. Maintained by hand; people may be out of date. |
| **Docs site** (Markdown) | the published pages | what the reader saw |

**People and teams.** At least four writing teams, one of which covers two products. A "Docs
Triage Agent" service user that the agent acts as. A few internal non-writers (support engineer,
consultant) to test the internal-submitter rule. Every product appears on the wiki.

**URLs.** `https://docs.acme.example/<product>/<section>/<page>` maps to the repo path
`<product>/<section>/<page>.md`. Deterministic, unit-tested. A URL that doesn't fit the pattern is
an error the agent reports.

**Item IDs.** `FB-<n>`. Statuses: `New`, `Assigned`, `In Progress`, `Closed`.

**Seed.** Deterministic, with dates relative to "now" so recency maths stays valid. Builds the
commit history and the backlog each scenario needs. Rebuilt on every container start and by a
reset action.

## 7. The agent

### 7.1 Trigger

The fixed message `Please triage feedback item FB-<id>`, sent after the item is created. The
agent reads every detail from the tracker. Analysis-only requests are free-form messages such as
"Don't change anything, just tell me who should own FB-24809."

### 7.2 Ranking writers (deterministic, in code)

`rank_doc_owners(page_url)` maps the URL to the repo path and ranks commit authors on the page
and its folder:

- **Score:** frequency (share of the page's commits, weight 0.40), recency (180-day half-life,
  weight 0.35), and recent work on sibling pages in the same folder (weight 0.25). Commits that
  touch more than 25 files are ignored as bulk changes. All tunables in one block.
- **Each candidate** carries the score, commit evidence in words, tracker user id, and
  **eligibility** (active and a writer) with a reason when not.
- **Flags:** `low_confidence` when the top two eligible writers are within 0.10, or when the top
  eligible writer has no commits anywhere in 120 days, with the reason; and no eligible writer at
  all.

The wiki cross-check is the agent's job: it reads the wiki page, compares, and explains.

### 7.3 What the agent does

**Step 0, status check.** `get_feedback_item` first. If the item has an assignee or isn't `New`,
stop and reply `FB-<id> is already assigned to <name> (status <status>); no changes made.`

**Analysis-only mode.** Full analysis, zero writes. Reply with the recommended writer, the
runner-up, confidence, the wiki cross-check, and whether the current assignee (if any) matches.

**Triage:**

1. Read the item. `rank_doc_owners` on its URL. `get_team_directory` for the team, manager and
   triager. `find_user` on the triager, the chosen writer (for the manager) and the submitter.
   `fetch_doc_page` to see what the reader saw.
2. Choose the highest-ranked eligible writer. If the wiki disagrees (lists someone else, or lists
   someone who has left or moved), go with the commits and say so.
3. Classify: **positive** (praise, nothing to fix), **doc issue**, or **possible product issue**
   (behaviour that may be a bug). A thumbs-up that reports a problem is actionable.
4. Act:
   - **Doc issue / possible product issue:** `reassign_item` to the writer. `add_followers`: the
     writer's manager, plus the submitter if `find_user` says they're internal. `post_comment`
     with the internal note, mentioning the writer and the triager, and the close second if
     flagged.
   - **Positive:** `post_comment` thanking the writer and manager, mentioning the triager;
     `close_item`. No reassignment.
   - **No eligible writer, or a URL that can't be mapped:** one comment mentioning only the
     triager, explaining why. Nothing assigned.
   - If `reassign_item` fails, move to the next eligible writer.
   - If the wiki's triager isn't in the tracker or is inactive: triage anyway, leave them out,
     and say the rotation entry needs fixing.

**Internal note template (doc issues):**

```
**Summary:** <what the reader reported>
**Suggested fix:**
- <concrete, page-specific change, quoting the current text>
**Possible product issue:** confirm with engineering before changing the docs.   (only if flagged)
**Why you:** <commit evidence; wiki agreement or disagreement; who was passed over and why>
**Confidence:** <High | Medium | Low> - <close second / inactivity / wiki note, if any>
@<Writer> cc @<Triager> (triage review)
```

The note is internal. The agent never writes to the reader.

### 7.4 Tools

| Tool | Reads/writes | System |
|---|---|---|
| `get_feedback_item(item_id)` | read | tracker |
| `rank_doc_owners(page_url)` | read | git host + tracker |
| `get_team_directory()` | read | wiki |
| `fetch_doc_page(page_url)` | read | docs site |
| `find_user(email)` | read | tracker (adds `internal: true` for `@acme.example`) |
| `reassign_item(item_id, assignee_user_id)` | write | tracker |
| `add_followers(item_id, user_ids)` | write | tracker |
| `post_comment(item_id, body, mention_user_ids)` | write | tracker |
| `close_item(item_id, resolution)` | write | tracker |

Errors come back as `{"error": "..."}` strings so the agent can adjust. The tracker mock refuses
to assign inactive users or non-writers, and refuses any change to a closed item.

### 7.5 Package layout (builder may adjust)

```
src/docs_triage/      agent.py, tools.py, scoring.py, config.py, urlmap.py,
                      prompts/, clients/ (tracker, git_host, wiki, docs_site), seed/
src/webapp/           FastAPI app, templates, static assets
data/                 docs_site/ and wiki/ Markdown
scenarios/            one JSON per scenario: shared by demo presets, tests and evals
evals/                dataset, target, checks, judge, runner, variants, replay
scripts/              reset, new_feedback (calls the web API, local or deployed)
deploy/               setup.sh (once), deploy.sh, destroy.sh
.github/workflows/    ci.yml, deploy.yml, destroy.yml
docs/                 design/, roadmap.md, decisions/, deploy-guide.md, evals.md
langgraph.json        local Studio only
Dockerfile
```

## 8. Demo web app

Server-rendered FastAPI with Jinja templates and a little JavaScript.

- **Acme docs site:** a home page listing products, and the docs pages rendered from Markdown.
  Each page has a feedback widget: thumbs up or down, a comment, an email. **Preset** buttons fill
  the widget with a scenario's comment and email; the text stays editable. Submitting creates an
  `FB-` item, triggers the agent, and streams its tool calls live (server-sent events), ending with
  the agent's reply and a link to the item.
- **Triage queue:** items with status, assignee and created time. An item page shows history,
  followers and the rendered internal note, plus a **trace link**. Buttons: **Re-check owner
  (analysis only)**, which shows the agent's reply and changes nothing; and **Reset demo**.
- **Trace links** point at the LangSmith run and open only for members of the LangSmith
  workspace. For the README, use LangSmith's public share links on a few runs.
- **Concurrency:** agent runs are serialized with a lock. One instance, one SQLite file.
- **Run limit:** at most `MAX_RUNS_PER_HOUR` agent runs (default 30). Beyond that, the API refuses
  with a clear message.

Same image everywhere: `uv run` on the laptop, `docker run` on the laptop, Cloud Run in the cloud.

## 9. Production on Google Cloud

### 9.1 Runtime

- **Cloud Run** service, `min-instances=0`, `max-instances=1`, request timeout of 5 minutes. The
  agent runs inside the request, so Cloud Run's CPU allocation covers it.
- Mock data is seeded into the container's writable filesystem at start-up.
- **Secret Manager** holds the LLM and LangSmith keys, exposed to the service as env vars. Secret
  values are added by hand with `gcloud`, never written into scripts or the repo.
- A dedicated **runtime service account** with only the roles it needs.

### 9.2 Security and cost limits

- **Login gate:** Identity-Aware Proxy enabled directly on the Cloud Run service, allowing only
  the author's Google account. Nothing is reachable without signing in. The builder confirms early
  that streaming responses work through IAP.
- **LLM spend cap:** a dedicated workspace or project in the model provider's console, with a hard
  monthly spend limit and its own API key. Plus the app's run limit (section 8).
- **GCP budget alert** on the project. Budgets alert; they don't stop spending.

### 9.3 Setup, deploy, destroy

- **`deploy/setup.sh`**, run once from the laptop and safe to re-run: enables the APIs, creates
  the Artifact Registry repository, the runtime and deployer service accounts, the secret
  containers, Workload Identity Federation for GitHub Actions, the budget alert, and the IAP
  settings.
- **`deploy/deploy.sh`**: build the image, push it to Artifact Registry, deploy the Cloud Run
  service with IAP on, print the URL.
- **`deploy/destroy.sh`**: delete the Cloud Run service. What remains (image registry, empty
  service accounts, secrets) costs cents per month.

The same scripts run on the laptop and in GitHub Actions.

### 9.4 CI/CD (GitHub Actions)

- **`ci.yml`** on every push and pull request: lint and offline tests. No LLM calls.
- **`deploy.yml`** and **`destroy.yml`**, manual (`workflow_dispatch`), running the scripts above.
- Authentication to GCP through Workload Identity Federation. No service account key files
  anywhere.
- **Only the author can deploy or destroy.** Only users with write access can start a manual
  workflow, and the Workload Identity Federation provider accepts tokens only from this
  repository's `main` branch and the author's GitHub user. Once the repo is public, a GitHub
  Environment with the author as required reviewer is added on top.

### 9.5 Observability

- **LangSmith tracing** to a project per agent (`docs-triage`), with metadata on every run: agent
  name, environment (`local` or `prod`), item id, git commit, model. Cost, tokens, latency and
  errors per agent come from LangSmith.
- **Structured JSON logs** to Cloud Logging: one line per agent run with item id, outcome,
  duration and trace id.
- A **health endpoint** for Cloud Run.

## 10. Testing and evals

- **Offline tests** (pytest, no LLM, run in CI): URL mapping, scoring and eligibility, each mock
  client's reads, writes and refusals, seed integrity (every scenario produces its expected
  ranking), tools, agent wiring, web app routes (with a scripted fake model).
- **End-to-end** (on demand, real LLM): each scenario through the real agent, asserting on the
  tracker state afterwards.
- **LangSmith evals.** Dataset `docs-triage-scenarios`. Each run gets a fresh seeded world and
  returns a snapshot of the tracker afterwards. Code checks grade the objective rules (assignee,
  followers, mentions, status, note sections, tool order, nothing changed). An LLM judge grades the
  judgment calls (page-specific fix, explanations). Prompt variants plant a regression for a
  defect demo. Replay builds cases from recorded traces, so evals can run without a resettable
  world. A baseline at 3 repetitions on the default model is recorded in `docs/evals.md`.

### Scenarios

| Case | Setup | Expected |
|---|---|---|
| s1 | Clear doc fix; commits and wiki agree | Assigned to the top writer; manager follows (only the manager); writer and triager tagged; High confidence; page-specific fix |
| s2 | Most commits by a writer who moved to another product | The recent writer wins; the one who moved is never assigned; the note explains why |
| s3 | Wiki lists a writer who has left | Follows the commits; never assigns the inactive writer; the note flags the stale wiki |
| s4 | Praise | Closed with resolution; nobody assigned; writer, manager and triager tagged; no followers |
| s5 | Internal submitter reports a possible bug | Assigned; manager and submitter follow, nobody else; possible product issue flagged |
| s6 | Close second | Top writer assigned; runner-up named and tagged; confidence Low or Medium |
| s7 | Already assigned | Nothing changed; no write tools called; reply names the assignee |
| s8 | Analysis-only request | Nothing changed; no write tools; recommends the right writer over the current assignee |
| r1 | Wiki triager rotated | New triager tagged, previous one not |
| r2 | Wiki triager not in the tracker | Still triaged; triager not tagged; reply says the rotation entry needs fixing |
| e1 | Thumbs-up that reports a problem | Treated as actionable: assigned, not closed |
| e2 | Internal-domain submitter not in the tracker | Only the manager follows |

## 11. Documentation

- **README:** what it is, the assumptions from section 2, screenshots or a short GIF, the
  architecture diagram, a laptop quick start, links to everything else. A **"How this compares"**
  section: commercial tools do parts of this inside their own platforms (ServiceNow Now Assist,
  Jira Service Management's Rovo agents and Freshservice Freddy AI for tickets; Mintlify, GitBook
  and Fern for docs feedback; Canny and Productboard for feature requests). This template's
  differences: vendor-neutral, ownership drawn from several systems at once (tracker, git, wiki),
  open rules and deterministic ranking, and evals that prove behaviour.
- **`docs/deploy-guide.md`:** from a new GCP project to a running URL and back to zero, step by
  step, with what each command does and why, and the expected monthly cost.
- **`docs/decisions/`:** short records. 0001 plain agent over Deep Agents (with the
  measurements); 0002 one agent per department; 0003 Cloud Run and FastAPI over other hosting;
  0004 `gcloud` scripts before Terraform; 0005 mocks behind real-API-shaped interfaces.
- **`docs/evals.md`:** the cases, how to run them, the baseline, the defect demo, replay.
- **`docs/roadmap.md`:** Phases 2 to 4 and later ideas.

## 12. Build order

1. Acme world, mocks, scoring, tools, prompt, plain agent; offline tests green.
2. Evals; baseline recorded.
3. Web app: docs site, feedback widget, streaming, queue, analysis-only button, reset.
4. Container: Dockerfile, run locally, the same tests against the container.
5. GCP by hand from the laptop: `setup.sh`, then `deploy.sh`, login gate, spend limits, `destroy.sh`.
6. Private GitHub repository; CI.
7. Deploy and destroy workflows with Workload Identity Federation.
8. Docs: README, deploy guide, decisions, evals, roadmap.
9. Make the repository public.

Steps 4 to 7 are deliberately small, each ending in something that can be run and understood
before moving on.

## 13. Left to the builder

Product, team, people and page names in the mock world; exact wiki page format; exact note wording
beyond the template; web page layout and styling; GCP region; script structure; how the trace URL
is obtained from the run; lint tooling. The plan should state each choice.
