"""The agent as a module-level graph, for `langgraph dev` and Studio only (see langgraph.json).

Building it needs an API key, which is why it isn't in agent.py.
"""

from docs_triage.agent import build_agent

docs_triage = build_agent()
