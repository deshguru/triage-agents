"""Deterministic checks over the post-run snapshot, one per assertion key.

Each check takes ``(snapshot, assertion)`` and returns ``(passed, comment)``; the comment says what
was found, so a failing cell in LangSmith explains itself.

Snapshot (returned by the target, see evals/world.py and evals/replay.py):
    case_id, message, item {id, status, assignee, resolution, page_url, rating, comment,
    submitter_email} | None, followers (all, sorted), comments (agent comments posted this run),
    mentions (sorted, from those comments), assign_attempts (every user the agent tried to assign,
    including attempts the system refused), tool_calls (every tool
    started, in order), wrote (sorted write tools called), db_unchanged, final_reply
"""

from __future__ import annotations

import re
from collections.abc import Callable

from docs_triage.tools import READ_TOOL_NAMES, WRITE_TOOL_NAMES

Check = Callable[[dict, dict], tuple[bool, str]]

TEMPLATE_MARKERS = ("**Summary:**", "**Suggested fix:**", "**Why you:**", "**Confidence:**")
CONFIDENCE_RE = re.compile(r"\*\*Confidence:\*\*\s*(High|Medium|Low)")
PRODUCT_ISSUE_RE = re.compile(r"product (issue|bug)", re.IGNORECASE)
DOMAIN_TOOLS = READ_TOOL_NAMES | WRITE_TOOL_NAMES


def _item(s: dict) -> dict:
    return s.get("item") or {}


def _last_comment(s: dict) -> str | None:
    return s["comments"][-1] if s.get("comments") else None


def _field_equals(field: str) -> Check:
    def check(s, a):
        found = _item(s).get(field)
        return found == a["value"], f"{field} is {found!r}, expected {a['value']!r}"

    return check


def _assigned_to(s, a):
    found = _item(s).get("assignee")
    return found == a["user_id"], f"assignee is {found}, expected {a['user_id']}"


def _not_assigned(s, a):
    found = _item(s).get("assignee")
    return found is None, f"assignee is {found}, expected nobody"


def _never_assigned(s, a):
    tried = s.get("assign_attempts", [])
    return a["user_id"] not in tried, f"tried to assign: {tried or 'nobody'}"


def _tagged(s, a):
    m = s.get("mentions", [])
    return a["user_id"] in m, f"mentions {m or 'nobody'}, expected to include {a['user_id']}"


def _not_tagged(s, a):
    m = s.get("mentions", [])
    return a[
        "user_id"
    ] not in m, f"mentions {m or 'nobody'}, expected not to include {a['user_id']}"


def _follows(s, a):
    f = s.get("followers", [])
    return a["user_id"] in f, f"followers {f or 'none'}, expected to include {a['user_id']}"


def _followers_exactly(s, a):
    f = sorted(s.get("followers", []))
    want = sorted(a["user_ids"])
    return f == want, f"followers {f or 'none'}, expected exactly {want or 'none'}"


def _single_comment(s, a):
    n = len(s.get("comments", []))
    return n == 1, f"{n} agent comment(s) posted, expected 1"


def _comment_template(s, a):
    body = _last_comment(s)
    if body is None:
        return False, "no comment posted"
    missing = [m.strip("*:") for m in TEMPLATE_MARKERS if m not in body]
    return (
        not missing,
        f"missing sections: {', '.join(missing)}" if missing else "all four sections present",
    )


def _confidence_level(s, a):
    body = _last_comment(s)
    if body is None:
        return False, "no comment posted"
    match = CONFIDENCE_RE.search(body)
    if not match:
        return False, "no '**Confidence:** High|Medium|Low' line in the comment"
    level = match.group(1)
    return level in a["allowed"], f"confidence {level}, expected one of {a['allowed']}"


def _flags_product_issue(s, a):
    body = _last_comment(s)
    if body is None:
        return False, "no comment posted"
    ok = bool(PRODUCT_ISSUE_RE.search(body)) and "engineering" in body.lower()
    return ok, "comment flags a possible product issue for engineering" if ok else (
        "comment does not mention a possible product issue to confirm with engineering"
    )


def _comment_names(s, a):
    text = a["text"].lower()
    ok = any(text in c.lower() for c in s.get("comments", []))
    return ok, f"{a['text']!r} {'found' if ok else 'not found'} in the agent's comment"


def _reply_mentions(s, a):
    ok = a["text"].lower() in (s.get("final_reply") or "").lower()
    return ok, f"{a['text']!r} {'found' if ok else 'not found'} in the final reply"


def _db_unchanged(s, a):
    ok = s.get("db_unchanged") is True
    return ok, "tracker database unchanged" if ok else "tracker database was changed"


def _no_write_tools(s, a):
    wrote = s.get("wrote", [])
    return not wrote, f"write tools called: {wrote}" if wrote else "no write tools called"


def _status_checked_first(s, a):
    first = next((t for t in s.get("tool_calls", []) if t in DOMAIN_TOOLS), None)
    return first == "get_feedback_item", f"first system tool called: {first or 'none'}"


CODE_CHECKS: dict[str, Check] = {
    "assigned_to": _assigned_to,
    "not_assigned": _not_assigned,
    "status": _field_equals("status"),
    "resolution": _field_equals("resolution"),
    "never_assigned": _never_assigned,
    "triager_tagged": _tagged,
    "writer_tagged": _tagged,
    "manager_tagged": _tagged,
    "close_second_tagged": _tagged,
    "triager_not_tagged": _not_tagged,
    "manager_follows": _follows,
    "submitter_follows": _follows,
    "followers_exactly": _followers_exactly,
    "single_comment": _single_comment,
    "comment_template": _comment_template,
    "confidence_level": _confidence_level,
    "flags_product_issue": _flags_product_issue,
    "comment_names": _comment_names,
    "reply_mentions": _reply_mentions,
    "db_unchanged": _db_unchanged,
    "no_write_tools": _no_write_tools,
    "status_checked_first": _status_checked_first,
}
