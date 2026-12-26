"""The tracker: the documentation backlog, where each piece of reader feedback is an FB item.

The mock keeps everything in SQLite and enforces the rules a real tracker would: only active
writers can be assigned, and a closed item can't be changed.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

TRACKER_SCHEMA = """
CREATE TABLE users (
    id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL,            -- writer | manager | service | consultant | support
    product TEXT,
    manager_id TEXT REFERENCES users(id),
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE feedback_items (
    id TEXT PRIMARY KEY,           -- FB-<n>
    title TEXT NOT NULL,
    page_url TEXT NOT NULL,
    rating TEXT NOT NULL,          -- up | down
    comment TEXT,
    submitter_email TEXT NOT NULL,
    status TEXT NOT NULL,          -- New | Assigned | In Progress | Closed
    assignee_id TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    resolution TEXT
);
CREATE TABLE item_followers (
    item_id TEXT NOT NULL REFERENCES feedback_items(id),
    user_id TEXT NOT NULL REFERENCES users(id),
    added_at TEXT NOT NULL,
    PRIMARY KEY (item_id, user_id)
);
CREATE TABLE item_comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL REFERENCES feedback_items(id),
    author_id TEXT NOT NULL REFERENCES users(id),
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE comment_mentions (
    comment_id INTEGER NOT NULL REFERENCES item_comments(id),
    user_id TEXT NOT NULL REFERENCES users(id),
    PRIMARY KEY (comment_id, user_id)
);
CREATE TABLE item_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL REFERENCES feedback_items(id),
    actor_id TEXT NOT NULL REFERENCES users(id),
    field TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    changed_at TEXT NOT NULL
);
"""

ASSIGNABLE_ROLE = "writer"
_ITEM_ID = re.compile(r"^(?:FB-)?(\d+)$", re.IGNORECASE)


class TrackerError(Exception):
    """A request the tracker rejects. The message is written for the agent to act on."""


def init_tracker_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.executescript(TRACKER_SCHEMA)
    conn.close()


def normalize_item_id(raw: str) -> str:
    m = _ITEM_ID.match(raw.strip())
    if not m:
        raise ValueError(f"Not a feedback item ID: {raw!r} (expected FB-<number>)")
    return f"FB-{int(m.group(1))}"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Tracker(Protocol):
    """What the agent and the web app need from a tracker, shaped like a REST API."""

    def get_feedback_item(self, item_id: str) -> dict | None:
        """One item. Real: GET /rest/api/items/{id}?expand=assignee,followers,comments"""
        ...

    def list_items(self) -> list[dict]:
        """The backlog, newest first. Real: GET /rest/api/items?project=DOCS&sort=-created"""
        ...

    def get_history(self, item_id: str) -> list[dict]:
        """Every change to an item, oldest first. Real: GET /rest/api/items/{id}/history"""
        ...

    def get_user(self, user_id: str) -> dict | None:
        """Real: GET /rest/api/users/{id}"""
        ...

    def find_user_by_email(self, email: str) -> dict | None:
        """Case-insensitive. Real: GET /rest/api/users?email={email}"""
        ...

    def create_feedback_item(
        self, *, title: str, page_url: str, rating: str, comment: str, submitter_email: str
    ) -> str:
        """Add a New, unassigned item; returns its id. Real: POST /rest/api/items"""
        ...

    def reassign(self, item_id: str, assignee_id: str, actor_id: str) -> None:
        """Real: PUT /rest/api/items/{id}/assignee"""
        ...

    def add_followers(self, item_id: str, user_ids: list[str], actor_id: str) -> list[str]:
        """Returns the ids that were newly added. Real: POST /rest/api/items/{id}/followers"""
        ...

    def post_comment(
        self, item_id: str, author_id: str, body: str, mention_user_ids: list[str]
    ) -> int:
        """Returns the comment id. Real: POST /rest/api/items/{id}/comments {body, mentions}"""
        ...

    def close(self, item_id: str, resolution: str, actor_id: str) -> None:
        """Real: POST /rest/api/items/{id}/transitions {to: "Closed", resolution}"""
        ...


def _user_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["active"] = bool(d["active"])
    return d


def _brief(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "display_name": row["display_name"], "email": row["email"]}


class MockTrackerClient:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            with conn:  # one transaction: commit on success, roll back on error
                yield conn
        finally:
            conn.close()

    # --- reads ---------------------------------------------------------------------------

    def get_feedback_item(self, item_id: str) -> dict | None:
        item_id = normalize_item_id(item_id)
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM feedback_items WHERE id=?", (item_id,)).fetchone()
            if row is None:
                return None
            item = dict(row)
            assignee_id = item.pop("assignee_id")
            item.pop("updated_at")
            assignee = conn.execute("SELECT * FROM users WHERE id=?", (assignee_id,)).fetchone()
            item["assignee"] = _brief(assignee) if assignee else None
            item["followers"] = [
                _brief(r)
                for r in conn.execute(
                    "SELECT u.* FROM item_followers f JOIN users u ON u.id=f.user_id"
                    " WHERE f.item_id=? ORDER BY f.added_at, u.id",
                    (item_id,),
                )
            ]
            item["comments"] = [
                {"author": r["display_name"], "body": r["body"], "created_at": r["created_at"]}
                for r in conn.execute(
                    "SELECT c.body, c.created_at, u.display_name FROM item_comments c"
                    " JOIN users u ON u.id=c.author_id WHERE c.item_id=? ORDER BY c.id",
                    (item_id,),
                )
            ]
            return item

    def get_user(self, user_id: str) -> dict | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM users WHERE id=?", (user_id.strip(),)).fetchone()
            return _user_dict(row) if row else None

    def find_user_by_email(self, email: str) -> dict | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE lower(email)=?", (email.strip().lower(),)
            ).fetchone()
            return _user_dict(row) if row else None

    def list_items(self) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT i.id, i.title, i.status, u.display_name AS assignee, i.created_at"
                " FROM feedback_items i LEFT JOIN users u ON u.id=i.assignee_id"
                " ORDER BY i.created_at DESC, CAST(substr(i.id, 4) AS INTEGER) DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_history(self, item_id: str) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT h.*, u.display_name AS actor FROM item_history h"
                " JOIN users u ON u.id=h.actor_id WHERE h.item_id=? ORDER BY h.id",
                (normalize_item_id(item_id),),
            ).fetchall()
            names = {r["id"]: r["display_name"] for r in conn.execute("SELECT * FROM users")}
        return [
            {
                "actor": r["actor"],
                "field": r["field"].removesuffix("_id"),
                "old_value": names.get(r["old_value"], r["old_value"]),
                "new_value": names.get(r["new_value"], r["new_value"]),
                "changed_at": r["changed_at"],
            }
            for r in rows
        ]

    # --- writes --------------------------------------------------------------------------

    def create_feedback_item(
        self, *, title: str, page_url: str, rating: str, comment: str, submitter_email: str
    ) -> str:
        now = _now()
        with self._conn() as conn:
            ids = [normalize_item_id(r[0]) for r in conn.execute("SELECT id FROM feedback_items")]
            next_n = max((int(i.split("-")[1]) for i in ids), default=0) + 1
            item_id = f"FB-{next_n}"
            conn.execute(
                "INSERT INTO feedback_items (id, title, page_url, rating, comment, submitter_email,"
                " status, assignee_id, created_at, updated_at) VALUES (?,?,?,?,?,?,'New',NULL,?,?)",
                (item_id, title, page_url, rating, comment, submitter_email, now, now),
            )
        return item_id

    def reassign(self, item_id: str, assignee_id: str, actor_id: str) -> None:
        with self._conn() as conn:
            item = self._open_item(conn, item_id, "reassigned")
            user = self._user(conn, assignee_id)
            if not user["active"]:
                raise TrackerError(
                    f"{user['id']} ({user['display_name']}) is inactive and cannot be assigned"
                )
            if user["role"] != ASSIGNABLE_ROLE:
                raise TrackerError(
                    f"{user['id']} ({user['display_name']}) is a {user['role']}, not a writer,"
                    " and cannot be assigned"
                )
            now = _now()
            new_status = "Assigned" if item["status"] == "New" else item["status"]
            conn.execute(
                "UPDATE feedback_items SET assignee_id=?, status=?, updated_at=? WHERE id=?",
                (user["id"], new_status, now, item["id"]),
            )
            self._log(
                conn, item["id"], actor_id, "assignee_id", item["assignee_id"], user["id"], now
            )
            if new_status != item["status"]:
                self._log(conn, item["id"], actor_id, "status", item["status"], new_status, now)

    def add_followers(self, item_id: str, user_ids: list[str], actor_id: str) -> list[str]:
        with self._conn() as conn:
            item = self._open_item(conn, item_id, "followed")
            users = [self._user(conn, uid) for uid in user_ids]  # validate all first
            existing = {
                r[0]
                for r in conn.execute(
                    "SELECT user_id FROM item_followers WHERE item_id=?", (item["id"],)
                )
            }
            now = _now()
            added: list[str] = []
            for user in users:
                if user["id"] in existing or user["id"] in added:
                    continue
                conn.execute(
                    "INSERT INTO item_followers (item_id, user_id, added_at) VALUES (?,?,?)",
                    (item["id"], user["id"], now),
                )
                self._log(conn, item["id"], actor_id, "follower", None, user["id"], now)
                added.append(user["id"])
            if added:
                conn.execute("UPDATE feedback_items SET updated_at=? WHERE id=?", (now, item["id"]))
            return added

    def post_comment(
        self, item_id: str, author_id: str, body: str, mention_user_ids: list[str]
    ) -> int:
        with self._conn() as conn:
            item = self._open_item(conn, item_id, "commented on")
            author = self._user(conn, author_id)
            mentioned = list(dict.fromkeys(self._user(conn, uid)["id"] for uid in mention_user_ids))
            now = _now()
            cur = conn.execute(
                "INSERT INTO item_comments (item_id, author_id, body, created_at) VALUES (?,?,?,?)",
                (item["id"], author["id"], body, now),
            )
            comment_id = cur.lastrowid
            conn.executemany(
                "INSERT INTO comment_mentions (comment_id, user_id) VALUES (?,?)",
                [(comment_id, uid) for uid in mentioned],
            )
            conn.execute("UPDATE feedback_items SET updated_at=? WHERE id=?", (now, item["id"]))
            self._log(conn, item["id"], author["id"], "comment", None, str(comment_id), now)
            return comment_id

    def close(self, item_id: str, resolution: str, actor_id: str) -> None:
        with self._conn() as conn:
            item = self._open_item(conn, item_id, "closed again")
            now = _now()
            conn.execute(
                "UPDATE feedback_items SET status='Closed', resolution=?, updated_at=? WHERE id=?",
                (resolution, now, item["id"]),
            )
            self._log(conn, item["id"], actor_id, "status", item["status"], "Closed", now)
            self._log(conn, item["id"], actor_id, "resolution", item["resolution"], resolution, now)

    # --- undo (mock only) ----------------------------------------------------------------

    def checkpoint(self, item_id: str) -> dict:
        """The item's state now, for ``restore``. A real tracker has no such call: there, a retry
        would have to pick up a half-finished item instead."""
        with self._conn() as conn:
            item = self._item(conn, item_id)
            key = (item["id"],)
            return {
                "item": dict(item),
                "followers": [
                    r[0]
                    for r in conn.execute("SELECT user_id FROM item_followers WHERE item_id=?", key)
                ],
                "last_comment": conn.execute(
                    "SELECT COALESCE(MAX(id), 0) FROM item_comments WHERE item_id=?", key
                ).fetchone()[0],
                "last_change": conn.execute(
                    "SELECT COALESCE(MAX(id), 0) FROM item_history WHERE item_id=?", key
                ).fetchone()[0],
            }

    def restore(self, checkpoint: dict) -> None:
        """Undo everything that happened to the item since the checkpoint."""
        item = checkpoint["item"]
        keep = checkpoint["followers"]
        new_comments = (item["id"], checkpoint["last_comment"])
        with self._conn() as conn:
            conn.execute(
                "UPDATE feedback_items SET status=:status, assignee_id=:assignee_id,"
                " resolution=:resolution, updated_at=:updated_at WHERE id=:id",
                item,
            )
            conn.execute(
                "DELETE FROM comment_mentions WHERE comment_id IN"
                " (SELECT id FROM item_comments WHERE item_id=? AND id>?)",
                new_comments,
            )
            conn.execute("DELETE FROM item_comments WHERE item_id=? AND id>?", new_comments)
            conn.execute(
                "DELETE FROM item_history WHERE item_id=? AND id>?",
                (item["id"], checkpoint["last_change"]),
            )
            conn.execute(
                f"DELETE FROM item_followers WHERE item_id=?"
                f" AND user_id NOT IN ({','.join('?' * len(keep))})",
                (item["id"], *keep),
            )

    # --- helpers -------------------------------------------------------------------------

    def _item(self, conn: sqlite3.Connection, item_id: str) -> sqlite3.Row:
        try:
            item_id = normalize_item_id(item_id)
        except ValueError as e:
            raise TrackerError(str(e)) from e
        row = conn.execute("SELECT * FROM feedback_items WHERE id=?", (item_id,)).fetchone()
        if row is None:
            raise TrackerError(f"Item {item_id} not found")
        return row

    def _open_item(self, conn: sqlite3.Connection, item_id: str, action: str) -> sqlite3.Row:
        item = self._item(conn, item_id)
        if item["status"] == "Closed":
            raise TrackerError(f"{item['id']} is closed and cannot be {action}")
        return item

    def _user(self, conn: sqlite3.Connection, user_id: str) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM users WHERE id=?", (str(user_id).strip(),)).fetchone()
        if row is None:
            raise TrackerError(f"Unknown user {user_id}")
        return row

    @staticmethod
    def _log(conn, item_id, actor_id, field, old, new, when) -> None:
        conn.execute(
            "INSERT INTO item_history (item_id, actor_id, field, old_value, new_value, changed_at)"
            " VALUES (?,?,?,?,?,?)",
            (item_id, actor_id, field, old, new, when),
        )
