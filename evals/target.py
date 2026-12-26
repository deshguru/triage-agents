"""The target function that `evaluate()` calls once per example: run the agent, then return a
snapshot of the tracker."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel

from docs_triage.agent import build_agent
from docs_triage.prompts import load_system_prompt
from evals.variants import apply_variant
from evals.world import prepare_world, snapshot

RECURSION_LIMIT = 80


class ToolRecorder(BaseCallbackHandler):
    """Records every tool call as it starts, in order.

    Arguments are kept because some attempts leave no trace in the DB: the mock refuses to assign
    an inactive writer before anything is written, so only the call shows the agent tried.
    """

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    @property
    def names(self) -> list[str]:
        return [name for name, _ in self.calls]

    def assign_attempts(self) -> list[str]:
        return [
            args["assignee_user_id"]
            for name, args in self.calls
            if name == "reassign_item" and "assignee_user_id" in args
        ]

    def on_tool_start(self, serialized, input_str, *, inputs=None, **kwargs):
        name = (serialized or {}).get("name") or kwargs.get("name")
        if name:
            self.calls.append((name, dict(inputs) if isinstance(inputs, dict) else {}))


def run_agent(agent, message: str, case_id: str) -> tuple[ToolRecorder, str]:
    recorder = ToolRecorder()
    result = agent.invoke(
        {"messages": [{"role": "user", "content": message}]},
        {
            "recursion_limit": RECURSION_LIMIT,
            "callbacks": [recorder],
            "run_name": f"triage-{case_id}",
        },
    )
    return recorder, result["messages"][-1].text


def make_target(
    model: str | None = None,
    variant: str | None = None,
    model_factory: Callable[[], BaseChatModel] | None = None,
) -> Callable[[dict], dict]:
    system_prompt = apply_variant(load_system_prompt(), variant)

    def triage_target(inputs: dict) -> dict:
        with TemporaryDirectory(prefix="triage-eval-") as tmp:
            prepared = prepare_world(inputs, Path(tmp))
            chosen = model_factory() if model_factory else (model or prepared.settings.model)
            agent = build_agent(prepared.settings, chosen, system_prompt=system_prompt)
            recorder, reply = run_agent(agent, prepared.message, inputs["case_id"])
            return snapshot(
                prepared, inputs["case_id"], recorder.names, reply, recorder.assign_attempts()
            )

    return triage_target
