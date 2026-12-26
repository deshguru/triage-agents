"""Replay: run the agent against a recorded trace instead of the (mock) systems.

This is how evals work on a real system whose state you don't control: a production trace already
holds every tool call and its output. A replay example stores that recording; during the eval the
tools answer from it, and write tools change nothing, they only record what the agent tried to do.
The agent and its tool schemas are unchanged; only what sits behind the tools differs.

Recording is at the tool level (what the trace contains). The limit: a call whose arguments weren't
recorded has no answer. It gets an error, and is reported in the snapshot's ``replay_gaps``.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool, StructuredTool

from docs_triage.config import Settings, load_settings
from docs_triage.prompts import load_system_prompt
from docs_triage.tools import READ_TOOL_NAMES, WRITE_TOOL_NAMES, build_tools
from evals.variants import apply_variant

NO_RECORDING = json.dumps({"error": "no recorded response for this call"})
WRITE_OK = json.dumps({"ok": True})


@dataclass
class ReplayLog:
    writes: list[dict] = field(default_factory=list)  # {"name", "args"} for every write attempted
    gaps: list[dict] = field(
        default_factory=list
    )  # {"name", "args"} for read calls with no recording


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return json.dumps(content)


def tool_call_from_run(run_inputs: dict, run_outputs: dict, name: str) -> dict:
    """One LangSmith tool run -> {"name", "args", "output"} (output is the tool's string result)."""
    out = (run_outputs or {}).get("output")
    content = out.get("content") if isinstance(out, dict) else out
    return {"name": name, "args": dict(run_inputs or {}), "output": _text(content)}


def recording_from_tool_runs(runs) -> list[dict]:
    """Tool runs of one trace -> the recording: system tools only, in the order they started."""
    domain = READ_TOOL_NAMES | WRITE_TOOL_NAMES
    ordered = sorted((r for r in runs if r.name in domain), key=lambda r: r.start_time)
    return [tool_call_from_run(r.inputs, r.outputs, r.name) for r in ordered]


def _key(args: dict) -> str:
    return json.dumps(args, sort_keys=True, default=str)


def build_replay_tools(recording: list[dict], log: ReplayLog) -> list[BaseTool]:
    """Tools with the real names, descriptions and argument schemas, answering from ``recording``."""
    used: set[int] = set()

    def lookup(name: str, args: dict) -> str | None:
        matches = [
            i
            for i, r in enumerate(recording)
            if r["name"] == name and _key(r["args"]) == _key(args)
        ]
        unused = [i for i in matches if i not in used]
        if unused:
            used.add(unused[0])
            return recording[unused[0]]["output"]
        return recording[matches[-1]]["output"] if matches else None

    def make(template: BaseTool) -> BaseTool:
        name = template.name

        def run(**kwargs) -> str:
            recorded = lookup(name, kwargs)
            if name in WRITE_TOOL_NAMES:
                log.writes.append({"name": name, "args": kwargs})
                return recorded if recorded is not None else WRITE_OK
            if recorded is None:
                log.gaps.append({"name": name, "args": kwargs})
                return NO_RECORDING
            return recorded

        return StructuredTool.from_function(
            func=run, name=name, description=template.description, args_schema=template.args_schema
        )

    # Building the real tools only reads their schemas; it doesn't touch any database.
    return [make(t) for t in build_tools(Settings())]


def _initial_item(recording: list[dict]) -> dict | None:
    for r in recording:
        if r["name"] == "get_feedback_item":
            try:
                item = json.loads(r["output"])
            except json.JSONDecodeError:
                return None
            return None if "error" in item else item
    return None


def _id(user) -> str | None:
    return user.get("id") if isinstance(user, dict) else user


def replay_snapshot(
    case_id: str,
    message: str,
    recording: list[dict],
    log: ReplayLog,
    tool_calls: list[str],
    final_reply: str,
) -> dict:
    """Same shape as the seeded-world snapshot, derived from the recorded item plus attempted writes."""
    raw = _initial_item(recording)
    item = (
        None
        if raw is None
        else {
            "id": raw.get("id"),
            "status": raw.get("status"),
            "assignee": _id(raw.get("assignee")),
            "resolution": raw.get("resolution"),
            "page_url": raw.get("page_url"),
            "rating": raw.get("rating"),
            "comment": raw.get("comment"),
            "submitter_email": raw.get("submitter_email"),
        }
    )
    followers = {_id(f) for f in (raw or {}).get("followers", [])}
    comments, mentions, assign_attempts = [], set(), []
    for w in log.writes:
        args = w["args"]
        if w["name"] == "reassign_item" and item is not None:
            item["assignee"] = args["assignee_user_id"]
            assign_attempts.append(args["assignee_user_id"])
            if item["status"] == "New":
                item["status"] = "Assigned"
        elif w["name"] == "add_followers":
            followers.update(args.get("user_ids", []))
        elif w["name"] == "post_comment":
            comments.append(args.get("body", ""))
            mentions.update(args.get("mention_user_ids", []))
        elif w["name"] == "close_item" and item is not None:
            item["status"], item["resolution"] = "Closed", args.get("resolution")
    return {
        "case_id": case_id,
        "message": message,
        "item": item,
        "followers": sorted(f for f in followers if f),
        "comments": comments,
        "mentions": sorted(mentions),
        "assign_attempts": assign_attempts,
        "tool_calls": list(tool_calls),
        "wrote": sorted(set(tool_calls) & WRITE_TOOL_NAMES),
        "db_unchanged": not log.writes,
        "final_reply": final_reply,
        "replay_gaps": list(log.gaps),
    }


def make_replay_target(
    model: str | None = None,
    variant: str | None = None,
    model_factory: Callable[[], BaseChatModel] | None = None,
) -> Callable[[dict], dict]:
    from evals.target import build_agent, run_agent

    system_prompt = apply_variant(load_system_prompt(), variant)

    def replay_target(inputs: dict) -> dict:
        settings = load_settings()
        log = ReplayLog()
        tools = build_replay_tools(inputs["recording"], log)
        chosen = model_factory() if model_factory else (model or settings.model)
        agent = build_agent(settings, chosen, system_prompt=system_prompt, tools=tools)
        recorder, reply = run_agent(agent, inputs["message"], inputs["case_id"])
        return replay_snapshot(
            inputs["case_id"], inputs["message"], inputs["recording"], log, recorder.names, reply
        )

    return replay_target
