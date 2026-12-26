"""Run the agent on one item and stream what it does.

A run never raises: the caller gets ``tool`` events, then exactly one ``reply`` or ``error``. Each run
carries metadata for its LangSmith trace and writes one JSON log line.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from langchain_core.messages import AIMessage
from langchain_core.tracers.langchain import wait_for_all_tracers
from langsmith import Client, uuid7

from docs_triage.config import Settings
from docs_triage.trigger import analysis_message, trigger_message

AGENT_NAME = "docs-triage"
RECURSION_LIMIT = 80
# A trace takes a moment to show up in LangSmith after the run.
TRACE_ATTEMPTS = 4
TRACE_RETRY_SECONDS = 1.0

log = logging.getLogger(__name__)


@dataclass
class RunEvent:
    kind: Literal["tool", "reply", "error"]
    data: dict  # tool: {"name"}; reply: {"text", "trace_url"}; error: {"message"}


async def stream_run(
    agent, item_id: str, mode: Literal["triage", "analysis"], settings: Settings
) -> AsyncIterator[RunEvent]:
    run_id = uuid7()
    config = {
        "run_id": run_id,
        "run_name": f"{AGENT_NAME}-{mode}",
        "recursion_limit": RECURSION_LIMIT,
        "tags": [AGENT_NAME, settings.app_env],
        "metadata": {
            "agent": AGENT_NAME,
            "env": settings.app_env,
            "item_id": item_id,
            "git_commit": settings.git_commit,
            "model": settings.model,
        },
    }
    message = analysis_message(item_id) if mode == "analysis" else trigger_message(item_id)
    inputs = {"messages": [{"role": "user", "content": message}]}

    started = time.monotonic()
    outcome, error = "cancelled", None  # stays this way if the caller stops listening
    reply = ""
    try:
        try:
            updates = agent.astream(inputs, config=config, stream_mode="updates")
            async with aclosing(updates):  # stops the agent if the caller stops listening
                async for update in updates:
                    for msg in _ai_messages(update):
                        for call in msg.tool_calls:
                            yield RunEvent("tool", {"name": call["name"]})
                        if not msg.tool_calls:
                            reply = msg.text.strip()
            if not reply:
                raise RuntimeError("the run ended without a reply from the agent")
        except Exception as e:  # noqa: BLE001 - whatever went wrong, the reader of the stream is told
            outcome, error = "error", type(e).__name__
            yield RunEvent("error", {"message": str(e) or error})
        else:
            outcome = "ok"
            trace_url = await asyncio.to_thread(_trace_url, run_id)
            yield RunEvent("reply", {"text": reply, "trace_url": trace_url})
    finally:
        _log_run(item_id, mode, outcome, error, time.monotonic() - started, run_id)


def _ai_messages(update: dict) -> list[AIMessage]:
    return [
        msg
        for node_update in update.values()
        for msg in (node_update or {}).get("messages", [])
        if isinstance(msg, AIMessage)
    ]


def _trace_url(run_id: UUID) -> str | None:
    """The run's page in LangSmith, or None. A missing link must never fail a finished run."""
    if os.environ.get("LANGSMITH_TRACING", "").lower() != "true":
        return None
    try:
        wait_for_all_tracers()
        client = Client()
    except Exception:  # noqa: BLE001
        return None
    for attempt in range(TRACE_ATTEMPTS):
        if attempt:
            time.sleep(TRACE_RETRY_SECONDS)
        try:
            return client.read_run(run_id).url
        except Exception:  # noqa: BLE001, S112 - most likely not there yet
            continue
    return None


def _log_run(item_id, mode, outcome, error, duration, run_id) -> None:
    # The error's type only: provider messages can quote parts of the request.
    record = {
        "severity": "ERROR" if outcome == "error" else "INFO",
        "event": "agent_run",
        "item_id": item_id,
        "mode": mode,
        "outcome": outcome,
        "duration_s": round(duration, 2),
        "run_id": str(run_id),
    }
    if error:
        record["error"] = error
    log.info(json.dumps(record))
