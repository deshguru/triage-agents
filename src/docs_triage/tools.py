"""The agent's tools: thin wrappers over the system clients.

Every tool returns a string (compact JSON, or Markdown for pages). Errors come back as
{"error": "..."} so that the agent can read them and adjust, instead of the run crashing.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime

from langchain_core.tools import BaseTool, tool

from docs_triage.clients.docs_site import MockDocsSiteClient
from docs_triage.clients.git_host import MockGitHostClient
from docs_triage.clients.tracker import ASSIGNABLE_ROLE, MockTrackerClient, TrackerError
from docs_triage.clients.wiki import MockWikiClient
from docs_triage.config import Settings
from docs_triage.scoring import rank_owners
from docs_triage.urlmap import repo_dir, url_to_repo_path

READ_TOOL_NAMES = frozenset(
    {"get_feedback_item", "rank_doc_owners", "get_team_directory", "fetch_doc_page", "find_user"}
)
WRITE_TOOL_NAMES = frozenset({"reassign_item", "add_followers", "post_comment", "close_item"})

INTERNAL_DOMAIN = "@acme.example"


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _error(message: str) -> str:
    return _json({"error": message})


def build_tools(settings: Settings, now: Callable[[], datetime] = _utcnow) -> list[BaseTool]:
    """The nine tools, bound to the systems in ``settings``. Nothing is opened until a call."""
    tracker = MockTrackerClient(settings.tracker_db)
    git_host = MockGitHostClient(settings.git_db)
    docs_site = MockDocsSiteClient(settings.data_dir / "docs_site")
    wiki = MockWikiClient(settings.data_dir / "wiki")
    actor = settings.agent_user_id

    def eligibility(email: str) -> tuple[str | None, str | None]:
        """Can this commit author be assigned in the tracker? -> (user_id, reason if not)."""
        user = tracker.find_user_by_email(email)
        if user is None:
            return None, "not a tracker user"
        if not user["active"]:
            return user["id"], "inactive in the tracker"
        if user["role"] != ASSIGNABLE_ROLE:
            return user["id"], f"{user['role']}, not a writer"
        return user["id"], None

    # --- read ------------------------------------------------------------------------------

    @tool
    def get_feedback_item(item_id: str) -> str:
        """Get a feedback item from the tracker (e.g. FB-24817): page URL, rating, reader comment,
        submitter email, status, current assignee, followers and comments. Call this first."""
        try:
            item = tracker.get_feedback_item(item_id)
        except ValueError as e:
            return _error(str(e))
        return _json(item) if item else _error(f"Item {item_id} not found")

    @tool
    def rank_doc_owners(page_url: str) -> str:
        """Rank the likely owners of a page on the docs site from the docs repo's commit history
        (how often, how recently, and work on other pages in the folder). Returns up to 5
        candidates with scores, commit evidence, email, tracker user_id and whether they can be
        assigned (eligible / ineligible_reason), plus a low_confidence flag computed over the
        eligible writers."""
        try:
            path = url_to_repo_path(page_url)
        except ValueError as e:
            return _error(str(e))
        commits = git_host.commits_touching(repo_dir(path))
        ranking = rank_owners(path, commits, git_host.last_commit_at, now(), eligibility)
        return _json(ranking.to_dict())

    @tool
    def get_team_directory() -> str:
        """Get the documentation team's page on the team wiki (Markdown): the team, manager and
        writers for each product, and the current feedback triager. Kept up to date by hand, so
        it can be out of date."""
        return wiki.get_page()

    @tool
    def fetch_doc_page(page_url: str) -> str:
        """Get a published page from the docs site as Markdown, to see what the reader saw."""
        try:
            page = docs_site.fetch_page(page_url)
        except ValueError as e:
            return _error(str(e))
        return page if page is not None else _error(f"Page not found on the docs site: {page_url}")

    @tool
    def find_user(email: str) -> str:
        """Look up a tracker user by email. Returns id, name, role (writer, manager, ...),
        product, manager_id, active, and internal (true for Acme employees)."""
        user = tracker.find_user_by_email(email)
        if user is None:
            return _error(f"No tracker user with email {email}")
        return _json({**user, "internal": user["email"].lower().endswith(INTERNAL_DOMAIN)})

    # --- write (tracker only) --------------------------------------------------------------

    @tool
    def reassign_item(item_id: str, assignee_user_id: str) -> str:
        """Assign the feedback item to a writer (tracker user id, e.g. USR-1201).
        Only active users with role 'writer' can be assigned."""
        try:
            tracker.reassign(item_id, assignee_user_id, actor)
            item = tracker.get_feedback_item(item_id)
        except TrackerError as e:
            return _error(str(e))
        return _json(
            {
                "ok": True,
                "item_id": item["id"],
                "status": item["status"],
                "assignee": item["assignee"],
            }
        )

    @tool
    def add_followers(item_id: str, user_ids: list[str]) -> str:
        """Add tracker users (ids) as followers of the item. Skips people who already follow it."""
        try:
            added = tracker.add_followers(item_id, user_ids, actor)
        except TrackerError as e:
            return _error(str(e))
        return _json({"ok": True, "added": added})

    @tool
    def post_comment(item_id: str, body: str, mention_user_ids: list[str]) -> str:
        """Post an internal note on the item as the Docs Triage Agent. mention_user_ids are the
        tracker user ids to notify; also write each one as @Name in the body."""
        try:
            comment_id = tracker.post_comment(item_id, actor, body, mention_user_ids)
        except TrackerError as e:
            return _error(str(e))
        return _json({"ok": True, "comment_id": comment_id})

    @tool
    def close_item(item_id: str, resolution: str) -> str:
        """Close the feedback item with a short resolution, e.g. 'No action needed - positive
        feedback'."""
        try:
            tracker.close(item_id, resolution, actor)
        except TrackerError as e:
            return _error(str(e))
        return _json({"ok": True, "item_id": item_id, "status": "Closed"})

    return [
        get_feedback_item,
        rank_doc_owners,
        get_team_directory,
        fetch_doc_page,
        find_user,
        reassign_item,
        add_followers,
        post_comment,
        close_item,
    ]
