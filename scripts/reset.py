"""Rebuild the mock tracker and git host from seed data, so any scenario can be run again.

Usage: uv run python scripts/reset.py
"""

from __future__ import annotations

import sqlite3

from dotenv import load_dotenv

from docs_triage.config import load_settings
from docs_triage.seed.build import build_all


def _count(db, table: str) -> int:
    conn = sqlite3.connect(db)
    try:
        return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    finally:
        conn.close()


def main() -> None:
    load_dotenv()
    settings = load_settings()
    build_all(settings)
    print(f"Rebuilt {settings.tracker_db} and {settings.git_db}")
    print(
        f"  users: {_count(settings.tracker_db, 'users')}, "
        f"feedback items: {_count(settings.tracker_db, 'feedback_items')}, "
        f"commits: {_count(settings.git_db, 'commits')}"
    )


if __name__ == "__main__":
    main()
