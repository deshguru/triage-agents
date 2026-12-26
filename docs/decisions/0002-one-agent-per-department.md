# 0002: One agent per department

## Context

Documentation feedback, support tickets, IT requests and HR queries all need the same thing: find the
owner, assign the item, leave a note. One agent could handle every queue, or each could have its own.

## Decision

One agent per department, each with its own prompt, tools, data access, evals and monitoring.

## Consequences

- A change to one department's rules can't break another's, and each can release when it's ready.
- An agent can see only its own data. For HR, that's essential.
- Runs don't pay for instructions and tools that they don't use.
- Each department can use a different model.
- Some logic is duplicated at first. Phase 2 extracts a shared library, once two working agents show
  what they really have in common.
- Each agent needs a way to say "not mine" when an item lands in the wrong queue.
