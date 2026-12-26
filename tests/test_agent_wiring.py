"""The real agent loop and tools against the mock systems, with a scripted model."""

import json
import os
import subprocess
import sys

import pytest
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from docs_triage.agent import build_agent
from docs_triage.clients.tracker import MockTrackerClient
from docs_triage.config import REPO_ROOT
from docs_triage.seed import people as p
from docs_triage.seed.build import build_all
from docs_triage.tools import READ_TOOL_NAMES, WRITE_TOOL_NAMES
from docs_triage.trigger import create_feedback_item, load_scenario, trigger_message
from fakes import ScriptedModel, call, scripted


def ask(agent, text):
    return agent.invoke({"messages": [{"role": "user", "content": text}]})


def test_agent_runs_tools_against_the_mock_systems(settings):
    build_all(settings)
    item_id = create_feedback_item(settings, load_scenario("1", REPO_ROOT / "scenarios"))
    model = scripted(
        ("get_feedback_item", {"item_id": item_id}),
        ("reassign_item", {"item_id": item_id, "assignee_user_id": p.PRIYA}),
        ("add_followers", {"item_id": item_id, "user_ids": [p.DANIEL]}),
        (
            "post_comment",
            {"item_id": item_id, "body": "@Priya Raman", "mention_user_ids": [p.PRIYA, p.INGRID]},
        ),
        "Assigned to Priya Raman.",
    )
    result = ask(build_agent(settings, model=model), trigger_message(item_id))

    assert result["messages"][-1].text == "Assigned to Priya Raman."
    outputs = [m.content for m in result["messages"] if m.type == "tool"]
    assert len(outputs) == 4 and all('"error"' not in out for out in outputs), outputs
    item = MockTrackerClient(settings.tracker_db).get_feedback_item(item_id)
    assert item["assignee"]["id"] == p.PRIYA and item["status"] == "Assigned"
    assert [f["id"] for f in item["followers"]] == [p.DANIEL]
    assert [c["body"] for c in item["comments"]] == ["@Priya Raman"]


@pytest.mark.parametrize("override", [None, "PROMPT-X"])
def test_system_prompt_reaches_the_model(settings, override):
    seen = []

    class RecordingModel(ScriptedModel):
        def _generate(self, messages, *args, **kwargs):
            seen.append(messages[0].text if messages[0].type == "system" else "")
            return super()._generate(messages, *args, **kwargs)

    model = RecordingModel(messages=iter([AIMessage("done")]))
    ask(build_agent(settings, model=model, system_prompt=override), "hi")
    assert seen == [override] if override else "Docs Triage Agent" in seen[0]


def test_tools_can_be_replaced(settings):
    @tool
    def get_feedback_item(item_id: str) -> str:
        """Stub."""
        return "STUB"

    script = [
        AIMessage("", tool_calls=[call("get_feedback_item", {"item_id": "FB-1"}, 1)]),
        AIMessage("done"),
    ]
    agent = build_agent(
        settings, model=ScriptedModel(messages=iter(script)), tools=[get_feedback_item]
    )
    assert [m.content for m in ask(agent, "hi")["messages"] if m.type == "tool"] == ["STUB"]


def test_agent_module_imports_without_keys():
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
    subprocess.run([sys.executable, "-c", "import docs_triage.agent"], env=env, check=True)


def test_langgraph_json_points_at_the_graph(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")  # building the model needs some key
    config = json.loads((REPO_ROOT / "langgraph.json").read_text())
    assert config["graphs"] == {"docs_triage": "./src/docs_triage/graph.py:docs_triage"}
    assert config["env"] == ".env"
    from docs_triage.graph import docs_triage

    assert hasattr(docs_triage, "invoke")


def test_read_only_agent_has_no_write_tools(settings):
    bound = []

    class RecordingModel(ScriptedModel):
        def bind_tools(self, tools, **kwargs):
            bound.append({t.name for t in tools})
            return self

    for read_only in (False, True):
        model = RecordingModel(messages=iter([AIMessage("done")]))
        ask(build_agent(settings, model=model, read_only=read_only), "hi")
    assert bound == [READ_TOOL_NAMES | WRITE_TOOL_NAMES, READ_TOOL_NAMES]
