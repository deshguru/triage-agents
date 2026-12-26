# 0003: FastAPI on Cloud Run

## Context

The demo needs a small website and somewhere to run the agent. It has one user, a small personal
budget, and long idle periods.

- A **self-hosted LangGraph server** needs Postgres and Redis running all the time, so it can't scale
  to zero.
- **Vertex AI Agent Engine** runs the agent, but the website still needs hosting somewhere else, and
  the packaging is specific to Google.
- **One container on Cloud Run** can serve the pages and run the agent in the same process.

## Decision

One container: a FastAPI app with server-rendered pages, which runs the agent inside the request and
streams its tool calls to the browser. It's hosted on Cloud Run with no minimum instances and at most
one.

## Consequences

- It costs almost nothing when idle.
- The same image runs on a laptop and in the cloud, and a container is portable to any provider.
- A run lasts only as long as its request. If the browser disconnects, the run stops.
- The run lock, the hourly limit and the mock databases live in one process. More than one instance
  would need shared storage for them.
- Data resets whenever the container restarts. That's fine for a demo, but not for a real deployment.
