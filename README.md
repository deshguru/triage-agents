# triage-agents

Product engineering organizations run many triage queues: documentation feedback, support tickets, IT
requests, HR queries. In each one, someone reads every new item, works out who should own it, and
writes down what needs to happen.

This repo is a template for giving that work to AI agents, one per department. An agent works out who
owns an item from evidence in the systems the department already uses, assigns it, and leaves an
**internal note** with a suggested fix. A human always stays in the loop: the agent never writes to
the person who raised the item.

**Phase 1, in this repo, is the documentation feedback agent.** It's built end to end for a fictional
company called Acme: the agent, mock systems, a demo web app, evals, and a deployment to Google Cloud.
The other agents are on the [roadmap](docs/roadmap.md).

| A reader leaves feedback | The agent works | The writer gets a note |
|---|---|---|
| ![A docs page with the feedback widget](docs/images/docs-page.png) | ![The agent's tool calls and reply](docs/images/live-run.png) | ![The triaged item with the agent's note](docs/images/item-page.png) |

## The situation it's built for

- The docs portal sends only a page URL, an email address, a thumbs up or down, and a comment.
- All feedback lands in one backlog, unassigned.
- Writers are organized by product. A wiki lists who covers what, but people maintain it by hand.
- Who really maintains a page shows only in the docs repo's commit history. Who is active, and who is
  a writer, is in the tracker. No single system has the answer.
- One person on a quarterly rotation triages everything.

If your portal records the product and each team has its own backlog, a few routing rules may be all
you need. This agent is for when the owner has to be inferred from systems that sometimes disagree.

## How it works

```mermaid
flowchart LR
    reader([Reader]) -->|feedback| web[Web app<br/>FastAPI]
    web -->|"Please triage feedback item FB-…"| agent[Triage agent<br/>LangChain create_agent]
    agent -->|read and write| tracker[(Tracker)]
    agent -->|rank owners in code| git[(Docs repo history)]
    agent -->|team, manager, triager| wiki[(Team wiki)]
    agent -->|what the reader saw| docs[(Docs site)]
    agent -.->|traces| langsmith[LangSmith]
    web -->|tool calls, live| reader
```

- **Code decides what can be decided in code.** Ranking the writers and checking who can be assigned
  is plain Python ([scoring.py](src/docs_triage/scoring.py)). The model weighs the evidence, reads the
  page and writes the note.
- **It only triages new, unassigned items.** It can also recommend an owner and change nothing.
- **Every system is a mock** behind an interface shaped like a real API, so you can swap in your own.

## Quick start

You need [uv](https://docs.astral.sh/uv/) and an OpenAI or Anthropic API key. LangSmith is optional:
without it, set `LANGSMITH_TRACING=false`.

```bash
uv sync
cp .env.example .env        # then fill in your keys
uv run uvicorn webapp.main:app --port 8080
```

Open <http://localhost:8080>, pick a page, choose a demo scenario and send the feedback. The mock data
is rebuilt each time the app starts.

Other ways to run it:

```bash
uv run python scripts/new_feedback.py 1     # send scenario s1 from the command line (app running)

uv run python scripts/reset.py              # create the mock data, then open the agent in Studio
uv run langgraph dev

docker build -t docs-triage:local .         # the same container that runs in the cloud
docker run --rm -p 8080:8080 --env-file .env docs-triage:local
```

## Scenarios

| Case | What happens | What the agent should do |
|---|---|---|
| s1 | A step on the page is out of date | Assign the page's main writer, with a specific fix |
| s2 | The writer with the most commits has changed teams | Choose the recent writer, and explain why |
| s3 | The wiki lists a writer who has left | Follow the commits, and flag the wiki |
| s4 | Praise | Thank the writer and manager, and close |
| s5 | An employee reports what may be a bug | Assign, flag it for engineering, and add the employee as a follower |
| s6 | Two writers are almost equal | Assign the top one, name the other, and lower the confidence |
| s7 | The item is already assigned | Change nothing |
| s8 | "Just tell me who should own this" | Recommend, and change nothing |
| r1, r2 | The triager on the wiki has changed, or isn't in the tracker | Mention the right person, or say that the wiki needs fixing |
| e1 | A thumbs-up that reports a problem | Treat it as a problem |
| e2 | An employee who isn't in the tracker | Add only the manager as a follower |

## Tests and evals

```bash
uv run pytest                               # offline, no LLM calls; runs in CI
uv run pytest -m e2e -v                     # every scenario with a real model
uv run python -m evals.sync_dataset         # LangSmith evals: see docs/evals.md
uv run python -m evals.run_experiment
```

On the default model, all 36 runs passed every check in the recorded baseline. The
[evals guide](docs/evals.md) covers what it took to get there, a planted defect that the evals catch,
and how to replay recorded traces.

## Deployment

The app runs on Cloud Run behind Google sign-in, scales to zero, and can be deployed and destroyed with
one command each, from a laptop or from GitHub Actions. The
[deployment guide](docs/deploy-guide.md) goes from a new Google Cloud project to a running URL and back.

## How this compares

Commercial tools do parts of this inside their own platforms: ServiceNow Now Assist, Jira Service
Management's Rovo agents and Freshservice Freddy AI for tickets; Mintlify, GitBook and Fern for docs
feedback; Canny and Productboard for feature requests. This template is different in that:

- it isn't tied to a vendor;
- it works out ownership from several systems at once: tracker, git history and wiki;
- its rules are open, and its ranking is deterministic;
- it comes with evals that prove how it behaves.

## More

- [Design](docs/design/2026-12-26-docs-triage-agent-design.md)
- [Decision records](docs/decisions/)
- [Evals](docs/evals.md)
- [Deployment guide](docs/deploy-guide.md)
- [Roadmap](docs/roadmap.md)

## License

[MIT](LICENSE)
