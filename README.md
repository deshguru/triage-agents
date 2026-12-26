# triage-agents

AI agents that triage work items in a product engineering organization: work out who owns an item,
assign it, and leave an internal note with a suggested fix. A human always stays in the loop.

The first agent handles **reader feedback on documentation**, for a fictional company called Acme. It
runs against mock systems (a tracker, a git host, a wiki and a docs site), with a demo web app.

## Quick start

You need [uv](https://docs.astral.sh/uv/) and an Anthropic or OpenAI API key.

```bash
uv sync
cp .env.example .env        # then fill in your keys
uv run uvicorn webapp.main:app --port 8080
```

Open <http://localhost:8080>, pick a page, choose a demo scenario and send the feedback.

Or run it in a container:

```bash
docker build -t docs-triage:local .
docker run --rm -p 8080:8080 --env-file .env docs-triage:local
```

## Tests

```bash
uv run pytest               # offline, no LLM calls
uv run pytest -m e2e -v     # every scenario with a real model
```

## More

- [Design](docs/design/2026-12-26-docs-triage-agent-design.md)
- [Roadmap](docs/roadmap.md)
