"""The agent's instructions, kept as Markdown so that they can be read on their own."""

from pathlib import Path

PROMPT_FILE = Path(__file__).with_name("triage_system.md")


def load_system_prompt() -> str:
    return PROMPT_FILE.read_text(encoding="utf-8")
