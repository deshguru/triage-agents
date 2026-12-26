"""Replay: tools that answer from a recorded trace; write tools only record what the agent tried."""

import json
from pathlib import Path
from types import SimpleNamespace

from docs_triage.config import Settings
from docs_triage.seed import people as p
from docs_triage.tools import build_tools
from evals.replay import (
    ReplayLog,
    build_replay_tools,
    recording_from_tool_runs,
    replay_snapshot,
    tool_call_from_run,
)
from fakes import scripted

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "tool_run_example.json").read_text())

ITEM = {
    "id": "FB-24817",
    "title": "t",
    "page_url": "https://docs.acme.example/a/b/x",
    "rating": "down",
    "comment": "Step 4 is wrong",
    "submitter_email": "m@x.example",
    "status": "New",
    "resolution": None,
    "created_at": "2026-12-16",
    "assignee": None,
    "followers": [],
    "comments": [],
}
PRIYA = {
    "id": p.PRIYA,
    "display_name": "Priya Raman",
    "email": "priya.raman@acme.example",
    "role": "writer",
    "manager_id": p.DANIEL,
    "active": True,
    "internal": True,
}
REC = [
    {"name": "get_feedback_item", "args": {"item_id": "FB-24817"}, "output": json.dumps(ITEM)},
    {
        "name": "find_user",
        "args": {"email": "priya.raman@acme.example"},
        "output": json.dumps(PRIYA),
    },
    {
        "name": "reassign_item",
        "args": {"item_id": "FB-24817", "assignee_user_id": p.PRIYA},
        "output": '{"ok":true,"item_id":"FB-24817","status":"Assigned"}',
    },
]


def test_tool_call_from_run_fixture():
    tc = tool_call_from_run(FIXTURE["inputs"], FIXTURE["outputs"], FIXTURE["name"])
    assert tc["name"] == "find_user" and tc["args"] == {"email": "ingrid.novak@acme.example"}
    assert json.loads(tc["output"])["id"] == "USR-1001"


def test_tool_call_from_run_text_blocks():
    out = {"output": {"content": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]}}
    assert tool_call_from_run({"x": 1}, out, "t")["output"] == "ab"


def test_recording_from_tool_runs_orders_and_keeps_domain_tools():
    runs = [
        SimpleNamespace(
            name="find_user", inputs=FIXTURE["inputs"], outputs=FIXTURE["outputs"], start_time=2
        ),
        SimpleNamespace(name="some_builtin_tool", inputs={}, outputs={"output": "x"}, start_time=1),
        SimpleNamespace(
            name="get_feedback_item",
            inputs={"item_id": "FB-1"},
            outputs={"output": {"content": "{}"}},
            start_time=0,
        ),
    ]
    assert [r["name"] for r in recording_from_tool_runs(runs)] == ["get_feedback_item", "find_user"]


def test_replay_tools_have_real_schemas():
    real = {t.name: t for t in build_tools(Settings())}
    replay = {t.name: t for t in build_replay_tools(REC, ReplayLog())}
    assert set(replay) == set(real)
    for name, t in replay.items():
        assert t.description == real[name].description
        assert t.args == real[name].args


def test_replay_answers_matching_call_and_logs_gap():
    log = ReplayLog()
    tools = {t.name: t for t in build_replay_tools(REC, log)}
    assert tools["find_user"].invoke({"email": "priya.raman@acme.example"}) == REC[1]["output"]
    assert "no recorded response" in tools["find_user"].invoke({"email": "nobody@acme.example"})
    assert log.gaps == [{"name": "find_user", "args": {"email": "nobody@acme.example"}}]
    assert (
        tools["get_feedback_item"].invoke({"item_id": "FB-24817"}) == REC[0]["output"]
    )  # reused when used up
    assert tools["get_feedback_item"].invoke({"item_id": "FB-24817"}) == REC[0]["output"]


def test_replay_writes_are_recorded_never_executed():
    log = ReplayLog()
    tools = {t.name: t for t in build_replay_tools(REC, log)}
    assert (
        tools["reassign_item"].invoke({"item_id": "FB-24817", "assignee_user_id": p.PRIYA})
        == REC[2]["output"]
    )
    assert json.loads(
        tools["add_followers"].invoke({"item_id": "FB-24817", "user_ids": [p.DANIEL]})
    ) == {"ok": True}
    assert [w["name"] for w in log.writes] == ["reassign_item", "add_followers"] and log.gaps == []


def test_replay_snapshot_from_writes():
    log = ReplayLog(
        writes=[
            {"name": "reassign_item", "args": {"item_id": "FB-24817", "assignee_user_id": p.PRIYA}},
            {"name": "add_followers", "args": {"item_id": "FB-24817", "user_ids": [p.DANIEL]}},
            {
                "name": "post_comment",
                "args": {
                    "item_id": "FB-24817",
                    "body": "**Summary:** x",
                    "mention_user_ids": [p.PRIYA, p.INGRID],
                },
            },
        ]
    )
    tool_calls = ["get_feedback_item", "reassign_item", "add_followers", "post_comment"]
    s = replay_snapshot("s1", "Please triage feedback item FB-24817", REC, log, tool_calls, "Done.")
    assert s["item"]["assignee"] == p.PRIYA and s["item"]["status"] == "Assigned"
    assert s["item"]["page_url"] == ITEM["page_url"] and s["followers"] == [p.DANIEL]
    assert s["mentions"] == sorted([p.PRIYA, p.INGRID]) and s["comments"] == ["**Summary:** x"]
    assert s["assign_attempts"] == [p.PRIYA] and s["wrote"] == [
        "add_followers",
        "post_comment",
        "reassign_item",
    ]
    assert s["db_unchanged"] is False and s["replay_gaps"] == [] and s["final_reply"] == "Done."


def test_replay_snapshot_close_and_existing_assignee():
    assigned = {
        **ITEM,
        "status": "Assigned",
        "assignee": {"id": p.MARCUS, "display_name": "M", "email": "m@acme.example"},
        "followers": [{"id": p.VICTOR, "display_name": "V", "email": "v@acme.example"}],
    }
    rec = [
        {
            "name": "get_feedback_item",
            "args": {"item_id": "FB-24817"},
            "output": json.dumps(assigned),
        }
    ]
    s = replay_snapshot("s8", "m", rec, ReplayLog(), ["get_feedback_item"], "Hannah")
    assert s["item"]["assignee"] == p.MARCUS and s["followers"] == [p.VICTOR]
    assert s["db_unchanged"] is True and s["wrote"] == []
    closed = replay_snapshot(
        "s4",
        "m",
        REC,
        ReplayLog(
            writes=[
                {
                    "name": "close_item",
                    "args": {
                        "item_id": "FB-24817",
                        "resolution": "No action needed - positive feedback",
                    },
                }
            ]
        ),
        ["get_feedback_item", "close_item"],
        "Closed",
    )
    assert closed["item"]["status"] == "Closed" and closed["item"]["resolution"].startswith(
        "No action"
    )


def test_replay_target_runs_agent_on_recording():
    from evals.replay import make_replay_target

    target = make_replay_target(
        model_factory=lambda: scripted(
            ("get_feedback_item", {"item_id": "FB-24817"}),
            ("reassign_item", {"item_id": "FB-24817", "assignee_user_id": p.PRIYA}),
            "Assigned to Priya.",
        )
    )
    out = target(
        {
            "case_id": "s1",
            "message": "Please triage feedback item FB-24817",
            "source_run_id": "r",
            "recording": REC,
        }
    )
    assert out["item"]["assignee"] == p.PRIYA and out["tool_calls"] == [
        "get_feedback_item",
        "reassign_item",
    ]
    assert out["replay_gaps"] == [] and out["final_reply"] == "Assigned to Priya."


def test_replay_record_from_a_passing_run():
    from evals.build_replay_dataset import replay_record
    from evals.cases import CASES, example_id

    s1 = next(c for c in CASES if c.id == "s1")
    root = SimpleNamespace(
        id="11111111-1111-1111-1111-111111111111",
        outputs={"message": "Please triage feedback item FB-24817"},
    )
    runs = [
        SimpleNamespace(
            name=r["name"],
            inputs=r["args"],
            outputs={"output": {"content": r["output"]}},
            start_time=i,
        )
        for i, r in enumerate(REC)
    ]
    rec = replay_record(s1, root, runs)
    assert rec["id"] == str(example_id("replay-s1"))
    assert rec["inputs"]["message"] == "Please triage feedback item FB-24817"
    assert rec["inputs"]["recording"] == REC and rec["inputs"]["case_id"] == "s1"
    assert rec["outputs"] == {"assertions": s1.assertions}
    assert rec["metadata"] == {"case_id": "s1", "source_run_id": root.id}
