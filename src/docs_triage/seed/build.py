"""Build both mock databases from the seed data. Deterministic for a given `now`."""

from __future__ import annotations

import random
import sqlite3
from datetime import UTC, datetime

from docs_triage.clients.git_host import init_git_db, write_commits
from docs_triage.clients.tracker import init_tracker_db
from docs_triage.config import Settings
from docs_triage.seed import people as p
from docs_triage.seed.commits import background_commits, line_counts, scenario_commits
from docs_triage.seed.items import SeedItem, at, background_items, default_note, item_title

SEED = 42


def build_all(settings: Settings, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    for db in (settings.tracker_db, settings.git_db):
        db.unlink(missing_ok=True)
    build_git_host(settings, now)
    build_tracker(settings, now)


def build_git_host(settings: Settings, now: datetime) -> None:
    init_git_db(settings.git_db)
    commits = scenario_commits(now) + background_commits(now, random.Random(SEED))
    write_commits(settings.git_db, commits, line_counts)


def build_tracker(settings: Settings, now: datetime) -> None:
    init_tracker_db(settings.tracker_db)
    conn = sqlite3.connect(settings.tracker_db)
    with conn:
        conn.executemany(
            "INSERT INTO users VALUES (:id,:display_name,:email,:role,:product,:manager_id,:active)",
            p.USERS,
        )
        for item in background_items():
            _insert_item(conn, item, now)
    conn.close()


def _log(conn, item_id, actor, field, old, new, when):
    conn.execute(
        "INSERT INTO item_history (item_id, actor_id, field, old_value, new_value, changed_at)"
        " VALUES (?,?,?,?,?,?)",
        (item_id, actor, field, old, new, when),
    )


def _insert_item(conn: sqlite3.Connection, item: SeedItem, now: datetime) -> None:
    created = at(now, item.created_days)
    triaged = at(now, item.created_days, plus_hours=2)
    progressed = at(now, item.created_days, plus_hours=26)
    # Positive feedback is closed at triage time; fixes are closed after the work is done.
    closed = triaged if item.assignee is None else at(now, item.created_days, plus_hours=72)
    last = {"Assigned": triaged, "In Progress": progressed, "Closed": closed}[item.status]

    conn.execute(
        "INSERT INTO feedback_items VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            item.id,
            item_title(item),
            item.url,
            item.rating,
            item.comment,
            item.submitter,
            item.status,
            item.assignee,
            created,
            last,
            item.resolution,
        ),
    )
    actor = item.triaged_by
    status = "New"
    if item.assignee:
        _log(conn, item.id, actor, "assignee_id", None, item.assignee, triaged)
        _log(conn, item.id, actor, "status", "New", "Assigned", triaged)
        status = "Assigned"
        followers = [p.BY_ID[item.assignee]["manager_id"], *item.extra_followers]
        for uid in followers:
            conn.execute("INSERT INTO item_followers VALUES (?,?,?)", (item.id, uid, triaged))
            _log(conn, item.id, actor, "follower", None, uid, triaged)

    if item.note:
        body, mentions = item.note, [item.assignee] if item.assignee else []
    else:
        body, mentions = default_note(item)
    cur = conn.execute(
        "INSERT INTO item_comments (item_id, author_id, body, created_at) VALUES (?,?,?,?)",
        (item.id, actor, body, triaged),
    )
    conn.executemany(
        "INSERT INTO comment_mentions VALUES (?,?)",
        [(cur.lastrowid, uid) for uid in dict.fromkeys(mentions)],
    )
    _log(conn, item.id, actor, "comment", None, str(cur.lastrowid), triaged)

    worker = item.assignee or actor
    if item.status in ("In Progress",) or (item.status == "Closed" and item.assignee):
        _log(conn, item.id, worker, "status", status, "In Progress", progressed)
        status = "In Progress"
    if item.status == "Closed":
        _log(conn, item.id, worker, "status", status, "Closed", closed)
        _log(conn, item.id, worker, "resolution", None, item.resolution, closed)
