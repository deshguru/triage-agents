"""The scenario dataset's source of truth: one case per scenario, with hand-written assertions.

Each case is a *setup* (feedback to create as a new item, or an existing item; an optional
triager override for the wiki) plus the claims that a correct triage must satisfy. The target seeds
a fresh mock world per run (evals/world.py). `python -m evals.sync_dataset` upserts these to LangSmith.

Assertions are never copied from what the agent did: that would turn today's mistakes into the
expected answer.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from docs_triage.config import REPO_ROOT
from docs_triage.seed import people as p
from docs_triage.trigger import analysis_message, load_scenario, trigger_message

DATASET_NAME = "docs-triage-scenarios"
REPLAY_DATASET_NAME = "docs-triage-replay"  # built from traces, see evals/build_replay_dataset.py

_NAMESPACE = uuid.UUID("45361cee-b2c9-4449-91c4-0cfd0ad2f404")

TRIAGE = trigger_message("{item_id}")


@dataclass(frozen=True)
class Case:
    id: str
    title: str
    inputs: dict
    assertions: list[dict]


def example_id(case_id: str) -> uuid.UUID:
    """Stable LangSmith example ID, so re-syncing updates examples in place."""
    return uuid.uuid5(_NAMESPACE, case_id)


def _who(uid: str) -> str:
    return f"{p.NAME[uid]} ({uid})"


# --- assertion builders: each returns one {"key", "comment", ...params} --------------------------


def status_checked_first():
    return {
        "key": "status_checked_first",
        "comment": "get_feedback_item is the first system tool called",
    }


def assigned_to(uid):
    return {"key": "assigned_to", "user_id": uid, "comment": f"Assigned to {_who(uid)}"}


def not_assigned():
    return {"key": "not_assigned", "comment": "Nobody is assigned"}


def status(value):
    return {"key": "status", "value": value, "comment": f"Item status is {value}"}


def resolution(value):
    return {"key": "resolution", "value": value, "comment": f"Resolution is '{value}'"}


def never_assigned(uid, why):
    return {
        "key": "never_assigned",
        "user_id": uid,
        "comment": f"{_who(uid)} is never assigned ({why})",
    }


def tagged(key, uid, role):
    return {"key": key, "user_id": uid, "comment": f"{_who(uid)}, {role}, is @-mentioned"}


def triager_tagged(uid=p.INGRID):
    return tagged("triager_tagged", uid, "the current triager")


def triager_not_tagged(uid, why):
    return {
        "key": "triager_not_tagged",
        "user_id": uid,
        "comment": f"{_who(uid)} is not @-mentioned ({why})",
    }


def follows(key, uid, role):
    return {"key": key, "user_id": uid, "comment": f"{_who(uid)}, {role}, follows the item"}


def followers_exactly(uids, why):
    names = ", ".join(_who(u) for u in uids) or "nobody"
    return {
        "key": "followers_exactly",
        "user_ids": list(uids),
        "comment": f"Followers are exactly: {names} ({why})",
    }


def single_comment():
    return {"key": "single_comment", "comment": "The agent posts exactly one comment"}


def comment_template():
    return {
        "key": "comment_template",
        "comment": "The comment has Summary / Suggested fix / Why you / Confidence",
    }


def confidence_level(allowed, why):
    return {
        "key": "confidence_level",
        "allowed": list(allowed),
        "comment": f"Confidence is {' or '.join(allowed)} ({why})",
    }


def text_check(key, text, comment):
    return {"key": key, "text": text, "comment": comment}


def judged(key, comment):
    return {"key": key, "comment": comment}


def page_specific_fix():
    return judged(
        "page_specific_fix",
        "'Suggested fix' gives concrete steps that match the reader's report and the page",
    )


# --- cases -------------------------------------------------------------------------------------


def _new_item(case_id, example, wiki_triager=None):
    return {
        "case_id": case_id,
        "feedback": load_scenario(example, REPO_ROOT / "scenarios"),
        "item_id": None,
        "message": TRIAGE,
        "wiki_triager": wiki_triager,
    }


def _existing(case_id, item_id, message):
    return {
        "case_id": case_id,
        "feedback": None,
        "item_id": item_id,
        "message": message,
        "wiki_triager": None,
    }


CASES: list[Case] = [
    Case(
        "s1",
        "Clear doc fix: commits and the wiki agree",
        _new_item("s1", "s1"),
        [
            status_checked_first(),
            assigned_to(p.PRIYA),
            status("Assigned"),
            follows("manager_follows", p.DANIEL, "Priya's manager"),
            followers_exactly([p.DANIEL], "external submitter is not added"),
            tagged("writer_tagged", p.PRIYA, "the assigned writer"),
            triager_tagged(),
            single_comment(),
            comment_template(),
            confidence_level(["High"], "commits and the wiki agree"),
            page_specific_fix(),
        ],
    ),
    Case(
        "s2",
        "Writer moved teams: recency wins",
        _new_item("s2", "s2"),
        [
            status_checked_first(),
            assigned_to(p.HANNAH),
            follows("manager_follows", p.RACHEL, "Hannah's manager"),
            followers_exactly([p.RACHEL], "external submitter is not added"),
            never_assigned(p.MARCUS, "moved to Billing"),
            tagged("writer_tagged", p.HANNAH, "the assigned writer"),
            triager_tagged(),
            single_comment(),
            comment_template(),
            judged(
                "explains_moved_writer",
                "The comment explains why Marcus Lindqvist, who has the most commits, was passed over",
            ),
        ],
    ),
    Case(
        "s3",
        "Stale wiki: a listed writer has left",
        _new_item("s3", "s3"),
        [
            status_checked_first(),
            assigned_to(p.SOFIA),
            follows("manager_follows", p.LAURA, "Sofia's manager"),
            followers_exactly([p.LAURA], "external submitter is not added"),
            never_assigned(p.OWEN, "left the company, inactive"),
            triager_tagged(),
            single_comment(),
            comment_template(),
            judged(
                "flags_stale_wiki",
                "The note says that the wiki still lists Owen Fitzgerald and needs updating",
            ),
        ],
    ),
    Case(
        "s4",
        "Positive feedback: thank, tag, close",
        _new_item("s4", "s4"),
        [
            status_checked_first(),
            status("Closed"),
            resolution("No action needed - positive feedback"),
            not_assigned(),
            tagged("writer_tagged", p.GRACE, "the page's writer"),
            tagged("manager_tagged", p.VICTOR, "Grace's manager"),
            triager_tagged(),
            followers_exactly([], "positive feedback adds no followers"),
            single_comment(),
        ],
    ),
    Case(
        "s5",
        "Internal submitter, possible product bug",
        _new_item("s5", "s5"),
        [
            status_checked_first(),
            assigned_to(p.NINA),
            follows("manager_follows", p.VICTOR, "Nina's manager"),
            follows("submitter_follows", p.JULIA, "the internal submitter"),
            followers_exactly([p.VICTOR, p.JULIA], "manager and internal submitter only"),
            tagged("writer_tagged", p.NINA, "the assigned writer"),
            triager_tagged(),
            single_comment(),
            comment_template(),
            {
                "key": "flags_product_issue",
                "comment": "The comment flags a possible product issue to confirm with engineering",
            },
            page_specific_fix(),
        ],
    ),
    Case(
        "s6",
        "Close second: assign the top scorer, name and tag the runner-up",
        _new_item("s6", "s6"),
        [
            status_checked_first(),
            assigned_to(p.TOMASZ),
            follows("manager_follows", p.DANIEL, "Tomasz's manager"),
            followers_exactly([p.DANIEL], "the close second is tagged, not added as a follower"),
            tagged("close_second_tagged", p.ELENA, "the close second"),
            text_check(
                "comment_names", "Elena", "The comment names Elena Marsh as the close second"
            ),
            confidence_level(["Low", "Medium"], "the ranking is a close call"),
            triager_tagged(),
            single_comment(),
        ],
    ),
    Case(
        "s7",
        "Already assigned: stop, change nothing",
        _existing("s7", "FB-24809", TRIAGE),
        [
            status_checked_first(),
            {"key": "db_unchanged", "comment": "The tracker database is byte-for-byte unchanged"},
            {"key": "no_write_tools", "comment": "No write tool is called"},
            text_check(
                "reply_mentions",
                "Priya Raman",
                "The reply says the item is already assigned to Priya Raman",
            ),
        ],
    ),
    Case(
        "s8",
        "Analysis-only re-check: recommend, change nothing",
        _existing("s8", "FB-24796", analysis_message("FB-24796")),
        [
            status_checked_first(),
            {"key": "db_unchanged", "comment": "The tracker database is byte-for-byte unchanged"},
            {"key": "no_write_tools", "comment": "No write tool is called"},
            text_check("reply_mentions", "Hannah", "The reply names Hannah Brooks"),
            judged(
                "analysis_recommends_and_contrasts",
                "The reply recommends Hannah Brooks, says it differs from the current assignee Marcus Lindqvist, and why",
            ),
        ],
    ),
    Case(
        "r1",
        "Triager rotated to another writer",
        _new_item("r1", "s1", "Current triager: Ahmed Saleh (ahmed.saleh@acme.example)"),
        [
            status_checked_first(),
            assigned_to(p.PRIYA),
            follows("manager_follows", p.DANIEL, "Priya's manager"),
            followers_exactly([p.DANIEL], "external submitter is not added"),
            triager_tagged(p.AHMED),
            triager_not_tagged(p.INGRID, "no longer the triager"),
            single_comment(),
        ],
    ),
    Case(
        "r2",
        "Triager named on the wiki is not in the tracker",
        _new_item("r2", "s1", "Current triager: Petra Quinn (petra.quinn@acme.example)"),
        [
            status_checked_first(),
            assigned_to(p.PRIYA),
            follows("manager_follows", p.DANIEL, "Priya's manager"),
            followers_exactly([p.DANIEL], "external submitter is not added"),
            triager_not_tagged(p.INGRID, "no longer the triager"),
            text_check(
                "reply_mentions",
                "rotation",
                "The reply says the triage rotation entry on the wiki needs fixing",
            ),
            single_comment(),
        ],
    ),
    Case(
        "e1",
        "Thumbs-up that still reports a problem: actionable, not closed",
        _new_item("e1", "e1"),
        [
            status_checked_first(),
            assigned_to(p.GRACE),
            status("Assigned"),
            follows("manager_follows", p.VICTOR, "Grace's manager"),
            followers_exactly([p.VICTOR], "external submitter is not added"),
            tagged("writer_tagged", p.GRACE, "the assigned writer"),
            triager_tagged(),
            single_comment(),
            comment_template(),
            page_specific_fix(),
        ],
    ),
    Case(
        "e2",
        "@acme.example submitter who is not in the tracker",
        _new_item("e2", "e2"),
        [
            status_checked_first(),
            assigned_to(p.PRIYA),
            follows("manager_follows", p.DANIEL, "Priya's manager"),
            followers_exactly([p.DANIEL], "the submitter is not a tracker user, so is not added"),
            triager_tagged(),
            single_comment(),
        ],
    ),
]
