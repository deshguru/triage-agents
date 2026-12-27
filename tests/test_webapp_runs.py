"""The run endpoint: streaming, one run at a time, failures, and the hourly limit."""

import asyncio
import contextlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import aclosing
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from docs_triage.agent import build_agent
from docs_triage.clients.tracker import MockTrackerClient
from docs_triage.seed import people as p
from docs_triage.seed.build import build_all
from fakes import ScriptedModel, call, scripted
from test_runner import FailingModel
from test_webapp_site import FEEDBACK
from webapp.app import LazyAgent, LockedStream, create_app, run_events
from webapp_helpers import BlockingAgent, ReplyAgent, sse_events

NEW = "FB-24817"
RUN = f"/api/items/{NEW}/run?mode=triage"


def test_stream_shows_tools_then_the_reply(settings):
    model = scripted(
        ("get_feedback_item", {"item_id": NEW}),
        ("reassign_item", {"item_id": NEW, "assignee_user_id": p.PRIYA}),
        "Assigned to Priya Raman.",
    )
    with TestClient(
        create_app(
            settings, lambda mode: build_agent(settings, model=model, read_only=mode == "analysis")
        )
    ) as client:
        client.post("/api/feedback", json=FEEDBACK)
        response = client.post(RUN)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-accel-buffering"] == "no"
    assert response.headers["cache-control"] == "no-cache"
    assert sse_events(response.text) == [
        ("tool", {"name": "get_feedback_item"}),
        ("tool", {"name": "reassign_item"}),
        ("reply", {"text": "Assigned to Priya Raman."}),
    ]
    item = MockTrackerClient(settings.tracker_db).get_feedback_item(NEW)
    assert item["assignee"]["id"] == p.PRIYA


def test_unknown_item_is_404(settings):
    with TestClient(create_app(settings, ReplyAgent)) as client:
        assert client.post("/api/items/FB-999999/run").status_code == 404
        assert client.post("/api/items/banana/run").status_code == 404


def test_unknown_mode_is_refused(settings):
    with TestClient(create_app(settings, ReplyAgent)) as client:
        assert client.post("/api/items/FB-24809/run?mode=delete").status_code == 422


def test_second_run_is_refused_while_one_is_in_progress(settings):
    agent = BlockingAgent()
    with (
        TestClient(create_app(settings, lambda mode: agent)) as client,
        ThreadPoolExecutor(1) as pool,
    ):
        first = pool.submit(client.post, "/api/items/FB-24809/run")
        assert agent.started.wait(5)
        second = client.post("/api/items/FB-24796/run")
        agent.release.set()
        assert second.status_code == 409
        assert second.json() == {"detail": "another run is in progress"}
        assert sse_events(first.result().text)[-1][0] == "reply"
        assert client.post("/api/items/FB-24796/run").status_code == 200  # free again


def test_model_failure_is_an_error_event_and_the_item_stays_new(settings):
    model = FailingModel(messages=iter([]))
    with TestClient(
        create_app(
            settings, lambda mode: build_agent(settings, model=model, read_only=mode == "analysis")
        )
    ) as client:
        client.post("/api/feedback", json=FEEDBACK)
        response = client.post(RUN)
        assert sse_events(response.text) == [
            ("error", {"message": "rate limit reached, try again later"})
        ]
        assert MockTrackerClient(settings.tracker_db).get_feedback_item(NEW)["status"] == "New"
        assert client.post(RUN).status_code == 200  # the failed run released the lock


def test_agent_that_cannot_be_built_is_an_error_event(settings):
    """For example, a missing API key. The site itself keeps working."""

    def factory(mode):
        raise ValueError("ANTHROPIC_API_KEY is not set")

    with TestClient(create_app(settings, factory)) as client:
        events = sse_events(client.post("/api/items/FB-24809/run").text)
        assert events == [("error", {"message": "ANTHROPIC_API_KEY is not set"})]
        assert client.get("/").status_code == 200


def test_agent_is_built_once(settings):
    built = []

    def factory(mode):
        built.append(mode)
        return ReplyAgent()

    with TestClient(create_app(settings, factory)) as client:
        assert built == []
        client.post("/api/items/FB-24809/run")
        client.post("/api/items/FB-24809/run")
    assert built == ["triage"]


def test_run_limit(settings):
    limited = replace(settings, max_runs_per_hour=2)
    with TestClient(create_app(limited, ReplyAgent)) as client:
        codes = [client.post("/api/items/FB-24809/run").status_code for _ in range(2)]
        third = client.post("/api/items/FB-24809/run")
    assert codes == [200, 200] and third.status_code == 429
    assert third.json() == {"detail": "run limit reached (2 per hour)"}


@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_lost_connection_stops_the_run_and_frees_the_lock(cleanup_fails):
    """The browser tab was closed: the run must not go on unseen, or block the next one."""
    closed = []

    async def source():
        try:
            while True:
                yield {"model": {"messages": []}}
        finally:
            closed.append(True)
            if cleanup_fails:
                raise asyncio.CancelledError

    class Agent:
        def astream(self, *args, **kwargs):
            return source()

    async def events():
        async with aclosing(LazyAgent(Agent).astream()) as updates:
            async for _ in updates:
                yield "event: tool\ndata: {}\n\n"

    async def send(message):
        if message["type"] == "http.response.body":
            raise OSError("client disconnected")

    async def receive():
        await asyncio.sleep(10)

    async def go():
        lock = asyncio.Lock()
        await lock.acquire()
        with contextlib.suppress(BaseException):
            await LockedStream(events(), lock)(
                {"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send
            )
        return lock.locked(), list(closed)

    assert asyncio.run(go()) == (False, [True])


class FailsAfterWriting(ScriptedModel):
    """Assigns the item, comments, and then hits a rate limit."""

    def _generate(self, messages, *args, **kwargs):
        if sum(m.type == "tool" for m in messages) == 3:
            raise RuntimeError("rate limit reached")
        return super()._generate(messages, *args, **kwargs)


def test_failure_after_a_write_leaves_the_item_untouched_and_retryable(settings):
    steps = [
        ("reassign_item", {"item_id": NEW, "assignee_user_id": p.PRIYA}),
        ("add_followers", {"item_id": NEW, "user_ids": [p.DANIEL]}),
        ("post_comment", {"item_id": NEW, "body": "Half done", "mention_user_ids": [p.PRIYA]}),
    ]
    script = [AIMessage("", tool_calls=[call(n, a, i)]) for i, (n, a) in enumerate(steps)]
    model = FailsAfterWriting(messages=iter(script))
    tracker = MockTrackerClient(settings.tracker_db)
    with TestClient(
        create_app(settings, lambda mode: build_agent(settings, model=model))
    ) as client:
        client.post("/api/feedback", json=FEEDBACK)
        before = tracker.get_feedback_item(NEW), tracker.get_history(NEW)
        other = tracker.get_feedback_item("FB-24803")
        events = sse_events(client.post(RUN).text)
        assert [kind for kind, _ in events] == ["tool", "tool", "tool", "error"]
        assert (tracker.get_feedback_item(NEW), tracker.get_history(NEW)) == before
        assert before[0]["status"] == "New"
        assert tracker.get_feedback_item("FB-24803") == other


def test_lost_connection_undoes_a_half_finished_run(settings):
    """The generator is closed after a write, before the agent has replied."""
    tracker = MockTrackerClient(settings.tracker_db)

    class Agent:
        async def astream(self, *args, **kwargs):
            tracker.reassign("FB-24803", p.KENJI, "USR-1000")
            tool = {"name": "reassign_item", "args": {}, "id": "1", "type": "tool_call"}
            yield {"model": {"messages": [AIMessage("", tool_calls=[tool])]}}
            await asyncio.sleep(10)

    async def go():
        async with aclosing(run_events(LazyAgent(Agent), "FB-24803", "triage", settings, {})) as ev:
            assert "reassign_item" in await anext(ev)
            assert tracker.get_feedback_item("FB-24803")["assignee"]["id"] == p.KENJI

    build_all(settings)
    asyncio.run(go())
    assert tracker.get_feedback_item("FB-24803")["assignee"]["id"] == p.HANNAH


def test_a_link_cannot_start_a_run(settings):
    """Runs cost money and change data, so opening or prefetching an address must not start one."""
    with TestClient(create_app(settings, ReplyAgent)) as client:
        assert client.get("/api/items/FB-24809/run").status_code == 405


def test_closing_the_page_after_the_reply_keeps_the_result(settings, monkeypatch):
    """The agent is done by then. Only the trace link is still missing."""
    tracker = MockTrackerClient(settings.tracker_db)

    class Agent:
        async def astream(self, *args, **kwargs):
            tracker.reassign("FB-24803", p.KENJI, "USR-1000")
            yield {"model": {"messages": [AIMessage("done")]}}

    async def go():
        async with aclosing(run_events(LazyAgent(Agent), "FB-24803", "triage", settings, {})) as ev:
            assert "event: reply" in await anext(ev)

    build_all(settings)
    asyncio.run(go())
    assert tracker.get_feedback_item("FB-24803")["assignee"]["id"] == p.KENJI
