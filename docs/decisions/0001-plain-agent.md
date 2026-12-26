# 0001: A plain agent loop, not Deep Agents

## Context

LangChain offers two ways to build this agent: `create_agent`, a plain tool-calling loop, and Deep
Agents, which adds planning, a virtual filesystem and subagents. Both were measured during
development with the same tools and prompt, on the same scenario:

| | Plain agent | Deep Agents |
|---|---|---|
| Input tokens | 38.2K | 60.3K (about 58% more) |
| Time | 10.5 s | 17.4 s (about 65% longer) |
| Outcome | Correct | The same |

The Deep Agents run never wrote a plan, used its filesystem or delegated to a subagent.

## Decision

Use `create_agent`. Triage is a short, bounded workflow: read an item, gather evidence from four
systems, make up to four writes, stop.

## Consequences

- Runs are cheaper and faster, and there are fewer moving parts to explain, test and trace.
- There's one dependency less.
- Open-ended work, such as investigating an issue across many long documents, would be a reason to
  look at Deep Agents again.
