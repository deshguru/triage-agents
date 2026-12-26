"""The git host: commit history of the docs repo."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class Commit:
    sha: str
    author_name: str
    author_email: str
    authored_at: datetime  # tz-aware UTC
    message: str
    files: tuple[str, ...]  # every file the commit touched


GIT_SCHEMA = """
CREATE TABLE commits (
    sha TEXT PRIMARY KEY,
    author_name TEXT NOT NULL,
    author_email TEXT NOT NULL,
    authored_at TEXT NOT NULL,     -- ISO-8601 UTC
    message TEXT NOT NULL
);
CREATE TABLE commit_files (
    sha TEXT NOT NULL REFERENCES commits(sha),
    path TEXT NOT NULL,
    additions INTEGER NOT NULL DEFAULT 0,
    deletions INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (sha, path)
);
CREATE INDEX commit_files_path ON commit_files(path);
"""


def init_git_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    with conn:
        conn.executescript(GIT_SCHEMA)
    conn.close()


def write_commits(db_path: Path, commits: Iterable[Commit], line_counts=None) -> None:
    """Load commits into the mock (used by seeding and tests; not part of the git host's API).

    ``line_counts(sha, path) -> (additions, deletions)`` is optional cosmetic detail.
    """
    conn = sqlite3.connect(db_path)
    with conn:
        for c in commits:
            conn.execute(
                "INSERT INTO commits VALUES (?,?,?,?,?)",
                (
                    c.sha,
                    c.author_name,
                    c.author_email,
                    c.authored_at.astimezone(UTC).isoformat(),
                    c.message,
                ),
            )
            for path in c.files:
                adds, dels = line_counts(c.sha, path) if line_counts else (0, 0)
                conn.execute("INSERT INTO commit_files VALUES (?,?,?,?)", (c.sha, path, adds, dels))
    conn.close()


class GitHost(Protocol):
    def commits_touching(self, path: str) -> list[Commit]:
        """Commits that changed a file, or anything in a folder, newest first.

        Real: GET /repos/{owner}/{repo}/commits?path={path}, then
        GET /repos/{owner}/{repo}/commits/{sha} for each commit's full file list.
        """
        ...

    def last_commit_at(self, author_email: str) -> datetime | None:
        """The author's latest commit anywhere in the repo.

        Real: GET /repos/{owner}/{repo}/commits?author={email}&per_page=1
        """
        ...


class MockGitHostClient:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)

    def _query(self, sql: str, params: tuple) -> list[sqlite3.Row]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def commits_touching(self, path: str) -> list[Commit]:
        path = path.strip("/")
        rows = self._query(
            "SELECT * FROM commits WHERE sha IN (SELECT sha FROM commit_files"
            " WHERE path = ? OR substr(path, 1, ?) = ?) ORDER BY authored_at DESC",
            (path, len(path) + 1, path + "/"),
        )
        commits = []
        for r in rows:
            files = tuple(
                f["path"]
                for f in self._query(
                    "SELECT path FROM commit_files WHERE sha=? ORDER BY path", (r["sha"],)
                )
            )
            commits.append(
                Commit(
                    sha=r["sha"],
                    author_name=r["author_name"],
                    author_email=r["author_email"],
                    authored_at=datetime.fromisoformat(r["authored_at"]),
                    message=r["message"],
                    files=files,
                )
            )
        return commits

    def last_commit_at(self, author_email: str) -> datetime | None:
        rows = self._query(
            "SELECT max(authored_at) AS last FROM commits WHERE lower(author_email)=?",
            (author_email.strip().lower(),),
        )
        last = rows[0]["last"] if rows else None
        return datetime.fromisoformat(last) if last else None
