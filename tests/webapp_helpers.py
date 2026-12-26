"""Shared by the web app tests: an app on temporary databases, with a stand-in for the agent."""

import json
import threading

from langchain_core.messages import AIMessage


def sse_events(text: str) -> list[tuple[str, dict]]:
    """Parse a text/event-stream body into (event, data) pairs."""
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((fields["event"], json.loads(fields["data"])))
    return events


class BlockingAgent:
    """Starts a run and then waits, so that a test can act while the run is in progress."""

    def __init__(self):
        self.started, self.release = threading.Event(), threading.Event()

    async def astream(self, inputs, config=None, *, stream_mode=None):
        import asyncio

        self.started.set()
        await asyncio.to_thread(self.release.wait, 10)
        yield {"model": {"messages": [AIMessage("done")]}}


class ReplyAgent:
    def __init__(self, mode=None):
        self.mode = mode

    async def astream(self, inputs, config=None, *, stream_mode=None):
        yield {"model": {"messages": [AIMessage("done")]}}
