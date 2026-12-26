"""Code checks grade the post-run snapshot. No LLM, no LangSmith."""

import pytest

from evals.checks import CODE_CHECKS

TEMPLATE = (
    "**Summary:** Step 4 is out of date.\n**Suggested fix:**\n- Replace Configure with Settings\n"
    "**Why you:** most commits\n**Confidence:** High - the wiki agrees\n@Priya Raman cc @Ingrid Novak"
)


def snap(**overrides):
    base = {
        "case_id": "s1",
        "message": "Please triage feedback item FB-24817",
        "item": {
            "id": "FB-24817",
            "status": "Assigned",
            "assignee": "USR-1201",
            "resolution": None,
            "page_url": "https://docs.acme.example/a/b/x",
            "rating": "down",
            "comment": "c",
            "submitter_email": "a@b.example",
        },
        "followers": ["USR-1101"],
        "comments": [TEMPLATE],
        "mentions": ["USR-1001", "USR-1201"],
        "assign_attempts": ["USR-1201"],
        "tool_calls": ["get_feedback_item", "rank_doc_owners", "reassign_item"],
        "wrote": ["add_followers", "post_comment", "reassign_item"],
        "db_unchanged": False,
        "final_reply": "Assigned to Priya Raman.",
    }
    item = {**base["item"], **overrides.pop("item", {})}
    return {**base, "item": item, **overrides}


def check(key, snapshot, **assertion):
    return CODE_CHECKS[key](snapshot, assertion)


def test_assigned_to():
    assert check("assigned_to", snap(), user_id="USR-1201")[0]
    passed, msg = check("assigned_to", snap(), user_id="USR-1204")
    assert not passed and "USR-1201" in msg


def test_not_assigned():
    assert check("not_assigned", snap(item={"assignee": None}))[0]
    assert not check("not_assigned", snap())[0]


def test_status_and_resolution():
    assert check("status", snap(), value="Assigned")[0]
    assert not check("status", snap(), value="Closed")[0]
    closed = snap(item={"status": "Closed", "resolution": "No action needed - positive feedback"})
    assert check("resolution", closed, value="No action needed - positive feedback")[0]
    assert not check("resolution", snap(), value="No action needed - positive feedback")[0]


def test_never_assigned():
    assert check("never_assigned", snap(), user_id="USR-1208")[0]
    assert not check(
        "never_assigned", snap(assign_attempts=["USR-1208", "USR-1206"]), user_id="USR-1208"
    )[0]


@pytest.mark.parametrize(
    "key", ["triager_tagged", "writer_tagged", "manager_tagged", "close_second_tagged"]
)
def test_tagged_keys(key):
    assert check(key, snap(), user_id="USR-1001")[0]
    assert not check(key, snap(), user_id="USR-1104")[0]


def test_triager_not_tagged():
    assert check("triager_not_tagged", snap(), user_id="USR-1213")[0]
    assert not check("triager_not_tagged", snap(), user_id="USR-1001")[0]


@pytest.mark.parametrize("key", ["manager_follows", "submitter_follows"])
def test_follows_keys(key):
    assert check(key, snap(), user_id="USR-1101")[0]
    passed, msg = check(key, snap(), user_id="USR-1302")
    assert not passed and "USR-1101" in msg


def test_followers_exactly():
    assert check(
        "followers_exactly",
        snap(followers=["USR-1302", "USR-1104"]),
        user_ids=["USR-1104", "USR-1302"],
    )[0]
    assert not check(
        "followers_exactly", snap(followers=["USR-1101", "USR-1302"]), user_ids=["USR-1101"]
    )[0]
    assert check("followers_exactly", snap(followers=[]), user_ids=[])[0]


def test_single_comment():
    assert check("single_comment", snap())[0]
    assert not check("single_comment", snap(comments=[TEMPLATE, TEMPLATE]))[0]
    assert not check("single_comment", snap(comments=[]))[0]


def test_comment_template():
    assert check("comment_template", snap())[0]
    passed, msg = check("comment_template", snap(comments=["**Summary:** x\n**Confidence:** High"]))
    assert not passed and "Suggested fix" in msg


def test_checks_tolerate_no_comment():
    for key, extra in [
        ("comment_template", {}),
        ("confidence_level", {"allowed": ["High"]}),
        ("flags_product_issue", {}),
    ]:
        passed, msg = check(key, snap(comments=[]), **extra)
        assert not passed and "no comment" in msg


def test_confidence_level():
    assert check("confidence_level", snap(), allowed=["High"])[0]
    passed, msg = check("confidence_level", snap(), allowed=["Low", "Medium"])
    assert not passed and "High" in msg
    assert not check("confidence_level", snap(comments=["no confidence line"]), allowed=["High"])[0]


def test_flags_product_issue():
    body = (
        TEMPLATE
        + "\n**Possible product issue:** confirm with Engineering before changing the docs."
    )
    assert check("flags_product_issue", snap(comments=[body]))[0]
    assert not check("flags_product_issue", snap())[0]
    assert not check("flags_product_issue", snap(comments=["Possible product bug."]))[0]


def test_comment_names_and_reply_mentions():
    assert check("comment_names", snap(comments=["close second: @elena marsh"]), text="Elena")[0]
    assert not check("comment_names", snap(), text="Elena")[0]
    assert check(
        "reply_mentions", snap(final_reply="Fix the triage ROTATION entry"), text="rotation"
    )[0]
    assert not check("reply_mentions", snap(), text="rotation")[0]


def test_db_unchanged_and_no_write_tools():
    assert check("db_unchanged", snap(db_unchanged=True))[0]
    assert not check("db_unchanged", snap())[0]
    assert check("no_write_tools", snap(wrote=[]))[0]
    passed, msg = check("no_write_tools", snap())
    assert not passed and "reassign_item" in msg


def test_status_checked_first_ignores_other_tools():
    ok, _ = check(
        "status_checked_first", snap(tool_calls=["some_builtin_tool", "get_feedback_item"])
    )
    bad, msg = check(
        "status_checked_first", snap(tool_calls=["rank_doc_owners", "get_feedback_item"])
    )
    assert ok and not bad and "rank_doc_owners" in msg
    assert not check("status_checked_first", snap(tool_calls=[]))[0]
