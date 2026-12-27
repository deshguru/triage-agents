"""Streaming a run: events in order, failures as events, one log line, metadata on the trace."""

import asyncio
import json
import logging
import uuid
from dataclasses import replace
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage

from docs_triage import runner
from docs_triage.agent import build_agent
from docs_triage.clients.tracker import MockTrackerClient
from docs_triage.config import REPO_ROOT
from docs_triage.runner import RunEvent, stream_run
from docs_triage.seed import people as p
from docs_triage.seed.build import build_all
from docs_triage.trigger import create_feedback_item, load_scenario
from fakes import ScriptedModel, scripted


class FailingModel(ScriptedModel):
    def _generate(self, *args, **kwargs):
        raise RuntimeError("rate limit reached, try again later")


class RecordingAgent:
    """Stands in for the compiled graph, to see what the runner passes to it."""

    def __init__(self, updates=None):
        self.updates = (
            [{"model": {"messages": [AIMessage("done")]}}] if updates is None else updates
        )

    async def astream(self, inputs, config=None, *, stream_mode=None):
        self.inputs, self.config, self.stream_mode = inputs, config, stream_mode
        for update in self.updates:
            yield update


@pytest.fixture
def item_id(settings):
    build_all(settings)
    return create_feedback_item(settings, load_scenario("1", REPO_ROOT / "scenarios"))


def collect(agent, item_id, settings, mode="triage") -> list[RunEvent]:
    async def go():
        return [e async for e in stream_run(agent, item_id, mode, settings)]

    return asyncio.run(go())


def log_lines(caplog):
    return [json.loads(r.getMessage()) for r in caplog.records if r.name == runner.log.name]


def test_streams_tool_names_then_reply(settings, item_id):
    model = scripted(
        ("get_feedback_item", {"item_id": item_id}),
        ("reassign_item", {"item_id": item_id, "assignee_user_id": p.PRIYA}),
        "Assigned to Priya Raman.",
    )
    events = collect(build_agent(settings, model=model), item_id, settings)
    assert events == [
        RunEvent("tool", {"name": "get_feedback_item"}),
        RunEvent("tool", {"name": "reassign_item"}),
        RunEvent("reply", {"text": "Assigned to Priya Raman."}),
    ]


def test_model_error_becomes_error_event(settings, item_id, caplog):
    caplog.set_level(logging.INFO)
    agent = build_agent(settings, model=FailingModel(messages=iter([])))
    events = collect(agent, item_id, settings)
    assert events == [RunEvent("error", {"message": "rate limit reached, try again later"})]
    assert MockTrackerClient(settings.tracker_db).get_feedback_item(item_id)["status"] == "New"
    (line,) = log_lines(caplog)
    assert line["outcome"] == "error" and line["error"] == "RuntimeError"


def test_run_without_a_reply_is_an_error(settings):
    events = collect(RecordingAgent(updates=[]), "FB-1", settings)
    assert [e.kind for e in events] == ["error"]


def test_logs_one_json_line(settings, caplog):
    caplog.set_level(logging.INFO)
    agent = RecordingAgent()
    collect(agent, "FB-1", settings, mode="analysis")
    (line,) = log_lines(caplog)
    assert line["event"] == "agent_run" and line["item_id"] == "FB-1"
    assert line["mode"] == "analysis" and line["outcome"] == "ok"
    assert line["duration_s"] >= 0 and line["run_id"] == str(agent.config["run_id"])


def test_abandoned_run_is_logged(settings, caplog):
    """The browser tab was closed: the generator is closed before the run finishes."""
    caplog.set_level(logging.INFO)

    async def go():
        call = {"name": "find_user", "args": {}, "id": "1", "type": "tool_call"}
        update = {"model": {"messages": [AIMessage("", tool_calls=[call])]}}
        stream = stream_run(RecordingAgent([update, update]), "FB-1", "triage", settings)
        await anext(stream)
        await stream.aclose()

    asyncio.run(go())
    (line,) = log_lines(caplog)
    assert line["outcome"] == "cancelled"


def test_run_metadata(settings):
    settings = replace(settings, app_env="prod", git_commit="abc1234", model="openai:x")
    agent = RecordingAgent()
    collect(agent, "FB-1", settings)
    assert isinstance(agent.config["run_id"], uuid.UUID)
    assert agent.config["metadata"] == {
        "agent": "docs-triage",
        "env": "prod",
        "item_id": "FB-1",
        "git_commit": "abc1234",
        "model": "openai:x",
    }
    assert agent.config["tags"] == ["docs-triage", "prod"]


@pytest.mark.parametrize(
    ("mode", "message"),
    [
        ("triage", "Please triage feedback item FB-1"),
        ("analysis", "Don't change anything, just tell me who should own FB-1."),
    ],
)
def test_mode_picks_the_message(settings, mode, message):
    agent = RecordingAgent()
    collect(agent, "FB-1", settings, mode=mode)
    assert agent.inputs == {"messages": [{"role": "user", "content": message}]}


def test_trace_url_when_tracing(settings, monkeypatch):
    agent = RecordingAgent()
    seen = []

    class FakeRuns:
        async def retrieve(self, run_id, *, project_id, selects):
            seen.append((run_id, project_id, selects))
            if len(seen) == 1:
                raise LookupError("not ingested yet")
            return SimpleNamespace(app_path="/o/1/projects/p/2/r/3?start_time=4")

    class FakeClient:
        runs = FakeRuns()

        def read_project(self, *, project_name):
            assert project_name == "my-project"
            return SimpleNamespace(id="P-1", url="https://eu.smith.example/o/1/projects/p/2")

    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setattr(runner, "get_tracer_project", lambda: "my-project")
    monkeypatch.setattr(runner, "Client", FakeClient)
    monkeypatch.setattr(runner, "TRACE_RETRY_SECONDS", 0)
    assert collect(agent, "FB-1", settings) == [
        RunEvent("reply", {"text": "done"}),  # first: the reader doesn't wait for LangSmith
        RunEvent("trace", {"url": "https://eu.smith.example/o/1/projects/p/2/r/3?start_time=4"}),
    ]
    assert seen == [(str(agent.config["run_id"]), "P-1", ["APP_PATH"])] * 2


def test_no_trace_event_when_langsmith_fails(settings, monkeypatch):
    class BrokenClient:
        def __init__(self):
            raise RuntimeError("no API key")

    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setattr(runner, "Client", BrokenClient)
    monkeypatch.setattr(runner, "TRACE_RETRY_SECONDS", 0)
    assert collect(RecordingAgent(), "FB-1", settings) == [RunEvent("reply", {"text": "done"})]


def test_slow_langsmith_does_not_hold_up_the_next_run(settings, monkeypatch, caplog):
    caplog.set_level(logging.INFO)

    async def slow(run_id):
        await asyncio.sleep(30)

    monkeypatch.setattr(runner, "_trace_url", slow)
    monkeypatch.setattr(runner, "TRACE_TIMEOUT_SECONDS", 0.2)
    assert [e.kind for e in collect(RecordingAgent(), "FB-1", settings)] == ["reply"]
    (line,) = log_lines(caplog)
    assert line["outcome"] == "ok" and line["duration_s"] < 0.1  # the agent's time only
