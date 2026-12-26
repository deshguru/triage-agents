"""A fresh, seeded copy of the mock systems for one eval run, and the snapshot taken after it.

Every run gets its own temp directory, so examples can run in parallel without seeing each other.
"""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
from dataclasses import dataclass, replace
from pathlib import Path

from docs_triage.config import REPO_ROOT, Settings, load_settings
from docs_triage.seed.build import build_all
from docs_triage.tools import WRITE_TOOL_NAMES
from docs_triage.trigger import create_feedback_item

WIKI_TRIAGER_LINE = "Current triager: Ingrid Novak (ingrid.novak@acme.example)"
WIKI_PAGE = Path("wiki") / "documentation-team.md"


@dataclass(frozen=True)
class PreparedCase:
    settings: Settings
    item_id: str
    message: str
    before_sha: str
    max_comment_id: int


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _q(db: Path, sql: str, params=()) -> list[tuple]:
    conn = sqlite3.connect(db)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def prepare_world(inputs: dict, root: Path) -> PreparedCase:
    """Seed the mock systems under ``root``, apply the wiki override, create the item if needed."""
    data_dir = REPO_ROOT / "data"
    if inputs.get("wiki_triager"):
        data_dir = root / "data"
        shutil.copytree(REPO_ROOT / "data", data_dir)
        wiki = data_dir / WIKI_PAGE
        text = wiki.read_text(encoding="utf-8")
        if WIKI_TRIAGER_LINE not in text:
            raise ValueError(f"The wiki page no longer contains {WIKI_TRIAGER_LINE!r}")
        wiki.write_text(text.replace(WIKI_TRIAGER_LINE, inputs["wiki_triager"]), encoding="utf-8")

    db_dir = root / "var"
    db_dir.mkdir(parents=True, exist_ok=True)
    settings = replace(load_settings(), db_dir=db_dir, data_dir=data_dir)
    build_all(settings)

    item_id = (
        create_feedback_item(settings, inputs["feedback"])
        if inputs.get("feedback")
        else inputs["item_id"]
    )
    db = settings.tracker_db
    ((max_comment,),) = _q(db, "SELECT COALESCE(MAX(id), 0) FROM item_comments")
    return PreparedCase(
        settings=settings,
        item_id=item_id,
        message=inputs["message"].replace("{item_id}", item_id),
        before_sha=_sha(db),
        max_comment_id=max_comment,
    )


def snapshot(
    prepared: PreparedCase,
    case_id: str,
    tool_calls: list[str],
    final_reply: str,
    assign_attempts: list[str],
) -> dict:
    """What the agent left behind in the tracker for this item, plus its tool calls and reply."""
    db, item_id, agent = (
        prepared.settings.tracker_db,
        prepared.item_id,
        prepared.settings.agent_user_id,
    )
    rows = _q(
        db,
        "SELECT id, status, assignee_id, resolution, page_url, rating, comment, submitter_email"
        " FROM feedback_items WHERE id=?",
        (item_id,),
    )
    keys = (
        "id",
        "status",
        "assignee",
        "resolution",
        "page_url",
        "rating",
        "comment",
        "submitter_email",
    )
    item = dict(zip(keys, rows[0])) if rows else None
    comments = _q(
        db,
        "SELECT id, body FROM item_comments WHERE item_id=? AND author_id=? AND id>? ORDER BY id",
        (item_id, agent, prepared.max_comment_id),
    )
    comment_ids = [c[0] for c in comments]
    mentions = (
        sorted(
            {
                r[0]
                for r in _q(
                    db,
                    f"SELECT user_id FROM comment_mentions WHERE comment_id IN"
                    f" ({','.join('?' * len(comment_ids))})",
                    comment_ids,
                )
            }
        )
        if comment_ids
        else []
    )
    return {
        "case_id": case_id,
        "message": prepared.message,
        "item": item,
        "followers": sorted(
            r[0] for r in _q(db, "SELECT user_id FROM item_followers WHERE item_id=?", (item_id,))
        ),
        "comments": [c[1] for c in comments],
        "mentions": mentions,
        "assign_attempts": list(assign_attempts),  # from the tool calls: refused attempts count too
        "tool_calls": list(tool_calls),
        "wrote": sorted(set(tool_calls) & WRITE_TOOL_NAMES),
        "db_unchanged": _sha(db) == prepared.before_sha,
        "final_reply": final_reply,
    }
