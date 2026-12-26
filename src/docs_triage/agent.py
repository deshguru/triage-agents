"""The triage agent: LangChain's standard tool-calling loop with our prompt and tools."""

from __future__ import annotations

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool

from docs_triage.config import Settings, load_settings
from docs_triage.prompts import load_system_prompt
from docs_triage.tools import WRITE_TOOL_NAMES, build_tools


def build_agent(
    settings: Settings | None = None,
    model: str | BaseChatModel | None = None,
    *,
    system_prompt: str | None = None,
    tools: list[BaseTool] | None = None,
    read_only: bool = False,
):
    """Build the agent.

    ``model`` overrides ``settings.model``; tests pass a scripted model. ``system_prompt`` and
    ``tools`` default to the real ones; evals replace them to try a prompt variant or to replay a
    recorded trace. ``read_only`` leaves out the write tools, so the agent can't change anything
    whatever the model decides.
    """
    settings = settings or load_settings()
    tools = build_tools(settings) if tools is None else tools
    if read_only:
        tools = [t for t in tools if t.name not in WRITE_TOOL_NAMES]
    return create_agent(
        model=model or settings.model,
        tools=tools,
        system_prompt=system_prompt or load_system_prompt(),
    )
