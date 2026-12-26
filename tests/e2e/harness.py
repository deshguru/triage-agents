"""End-to-end harness: the real agent and a real model on a freshly seeded world per test.

Run on demand:  uv run pytest -m e2e -v     (MODEL, in .env or the environment, picks the model)
"""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass

from dotenv import load_dotenv

from docs_triage.agent import build_agent
from docs_triage.config import REPO_ROOT, Settings
from docs_triage.tools import WRITE_TOOL_NAMES
from docs_triage.trigger import create_feedback_item, load_scenario, trigger_message

load_dotenv(REPO_ROOT / ".env")

KEY_FOR_PROVIDER = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}


@dataclass
class Run:
    reply: str
    called: set[str]

    @property
    def wrote(self) -> set[str]:
        return self.called & WRITE_TOOL_NAMES


class World:
    """A seeded copy of the mock systems, with helpers to run the agent and look at the tracker."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.db = settings.tracker_db

    def run(self, message: str, tag: str) -> Run:
        result = build_agent(self.settings).invoke(
            {"messages": [{"role": "user", "content": message}]},
            {"recursion_limit": 80, "tags": ["e2e", tag], "run_name": f"e2e-{tag}"},
        )
        messages = result["messages"]
        called = {tc["name"] for m in messages for tc in (getattr(m, "tool_calls", None) or [])}
        return Run(reply=messages[-1].text, called=called)

    def triage(self, scenario: str) -> tuple[str, Run]:
        item_id = create_feedback_item(
            self.settings, load_scenario(scenario, REPO_ROOT / "scenarios")
        )
        return item_id, self.run(trigger_message(item_id), scenario)

    # --- what the agent left in the tracker ------------------------------------------------

    def _rows(self, sql, params=()):
        conn = sqlite3.connect(self.db)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def status(self, item_id) -> str:
        return self._rows("SELECT status FROM feedback_items WHERE id=?", (item_id,))[0][0]

    def assignee(self, item_id) -> str | None:
        return self._rows("SELECT assignee_id FROM feedback_items WHERE id=?", (item_id,))[0][0]

    def followers(self, item_id) -> set[str]:
        rows = self._rows("SELECT user_id FROM item_followers WHERE item_id=?", (item_id,))
        return {r[0] for r in rows}

    def comments(self, item_id) -> list[str]:
        rows = self._rows("SELECT body FROM item_comments WHERE item_id=? ORDER BY id", (item_id,))
        return [r[0] for r in rows]

    def mentions(self, item_id) -> set[str]:
        rows = self._rows(
            "SELECT m.user_id FROM comment_mentions m JOIN item_comments c ON c.id=m.comment_id"
            " WHERE c.item_id=?",
            (item_id,),
        )
        return {r[0] for r in rows}

    def ever_assigned(self, item_id) -> set[str]:
        rows = self._rows(
            "SELECT new_value FROM item_history WHERE item_id=? AND field='assignee_id'", (item_id,)
        )
        return {r[0] for r in rows}

    def sha256(self) -> str:
        return hashlib.sha256(self.db.read_bytes()).hexdigest()
