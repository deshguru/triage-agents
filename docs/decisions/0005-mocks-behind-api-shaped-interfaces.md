# 0005: Mocks behind interfaces shaped like real APIs

## Context

The agent needs a tracker, a git host, a wiki and a docs site. Real ones would need accounts and
credentials, would be hard to reset between runs, and would tie the template to particular vendors.

## Decision

Mock all four. Each system has a Python `Protocol` whose methods name the real API call that they
stand in for, and a mock that implements it with SQLite or Markdown files. The mocks enforce the rules
that matter: the tracker refuses to assign inactive people or non-writers, or to change who is
assigned to a closed item.

## Consequences

- Anyone can run everything on a laptop, with only an LLM key.
- Tests and evals start from a fresh, known world every time.
- To use a real system, write a client with the same methods. The tools and the prompt stay the same.
- The mocks don't show what real APIs add: authentication, paging, rate limits and outages.
