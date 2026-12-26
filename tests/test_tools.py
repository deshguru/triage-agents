import json
import sqlite3
from datetime import UTC, datetime

import pytest

from docs_triage.clients.git_host import Commit, init_git_db, write_commits
from docs_triage.clients.tracker import MockTrackerClient, init_tracker_db
from docs_triage.seed import people as p
from docs_triage.seed.build import build_all
from docs_triage.tools import INTERNAL_DOMAIN, READ_TOOL_NAMES, WRITE_TOOL_NAMES, build_tools
from scenario_expectations import SCENARIOS

NOW = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
NAMES = [
    "get_feedback_item",
    "rank_doc_owners",
    "get_team_directory",
    "fetch_doc_page",
    "find_user",
    "reassign_item",
    "add_followers",
    "post_comment",
    "close_item",
]
S1_URL = SCENARIOS["s1"]["page_url"]


@pytest.fixture
def tools(settings):
    build_all(settings, now=NOW)
    return {t.name: t for t in build_tools(settings, now=lambda: NOW)}


def call(tools, name, **kwargs):
    out = tools[name].invoke(kwargs)
    assert isinstance(out, str)
    return out


def jcall(tools, name, **kwargs):
    return json.loads(call(tools, name, **kwargs))


def test_tool_names(settings):
    assert [t.name for t in build_tools(settings)] == NAMES
    assert READ_TOOL_NAMES | WRITE_TOOL_NAMES == set(NAMES) and INTERNAL_DOMAIN == "@acme.example"
    assert WRITE_TOOL_NAMES == {"reassign_item", "add_followers", "post_comment", "close_item"}
    assert all(t.description for t in build_tools(settings))


def test_get_feedback_item(tools):
    item = jcall(tools, "get_feedback_item", item_id="fb-24790")
    assert item["id"] == "FB-24790" and item["assignee"]["id"] == p.AHMED
    assert "error" in jcall(tools, "get_feedback_item", item_id="FB-1")
    assert "error" in jcall(tools, "get_feedback_item", item_id="banana")


def test_rank_tool_s1(tools):
    r = jcall(tools, "rank_doc_owners", page_url=S1_URL)
    assert r["candidates"][0]["email"] == p.EMAIL[p.PRIYA] and r["low_confidence"] is False


def test_rank_tool_returns_error_for_bad_url(tools):
    assert "error" in jcall(tools, "rank_doc_owners", page_url="https://docs.other.example/a/b/c")


def test_rank_tool_unknown_page_is_low_confidence(tools):
    url = "https://docs.acme.example/nowhere/x/y"
    r = jcall(tools, "rank_doc_owners", page_url=url)
    assert r["candidates"] == [] and r["low_confidence"] is True


def test_team_directory_and_page(tools):
    assert "Current triager: Ingrid Novak" in call(tools, "get_team_directory")
    assert "Delivery schedule" in call(tools, "fetch_doc_page", page_url=S1_URL)


def test_fetch_doc_page_missing(tools):
    out = jcall(tools, "fetch_doc_page", page_url=S1_URL.replace("schedule-reports", "nothing"))
    assert "not found" in out["error"]
    assert "error" in jcall(tools, "fetch_doc_page", page_url="nonsense")


def test_find_user_internal_flag(tools):
    julia = jcall(tools, "find_user", email="Julia.Weber@ACME.example")
    assert julia["id"] == p.JULIA and julia["internal"] is True and julia["role"] == "support"
    assert "error" in jcall(tools, "find_user", email="reader@reader.example")


def test_reassign_error_is_returned_not_raised(tools, settings):
    new_id = _new_item(settings)
    out = jcall(tools, "reassign_item", item_id=new_id, assignee_user_id=p.OWEN)
    assert "inactive" in out["error"]


def test_write_tools_happy_path(tools, settings):
    new_id = _new_item(settings)
    assert (
        jcall(tools, "reassign_item", item_id=new_id, assignee_user_id=p.PRIYA)["assignee"]["id"]
        == p.PRIYA
    )
    assert jcall(tools, "add_followers", item_id=new_id, user_ids=[p.DANIEL])["added"] == [p.DANIEL]
    cid = jcall(
        tools, "post_comment", item_id=new_id, body="hi", mention_user_ids=[p.PRIYA, p.INGRID]
    )["comment_id"]
    assert jcall(tools, "close_item", item_id=new_id, resolution="done")["status"] == "Closed"
    conn = sqlite3.connect(settings.tracker_db)
    authors = conn.execute("SELECT author_id FROM item_comments WHERE id=?", (cid,)).fetchall()
    actors = {
        r[0] for r in conn.execute("SELECT actor_id FROM item_history WHERE item_id=?", (new_id,))
    }
    conn.close()
    assert authors == [("USR-1000",)] and actors == {"USR-1000"}


def _new_item(settings):
    return MockTrackerClient(settings.tracker_db).create_feedback_item(
        title="t", page_url=S1_URL, rating="down", comment="c", submitter_email="r@reader.example"
    )


def test_rank_tool_marks_departed_writer_ineligible(tools):
    # Owen (left the company) has the most history on this page; Amara is the top eligible writer.
    url = "https://docs.acme.example/messaging/chat-widget/chat-routing"
    r = jcall(tools, "rank_doc_owners", page_url=url)
    by = {c["email"]: c for c in r["candidates"]}
    owen = by[p.EMAIL[p.OWEN]]
    assert (
        owen["eligible"] is False
        and "inactive" in owen["ineligible_reason"]
        and owen["user_id"] == p.OWEN
    )
    first_eligible = next(c for c in r["candidates"] if c["eligible"])
    assert first_eligible["user_id"] in {p.AMARA, p.SOFIA}
    assert not (r["low_confidence_reason"] or "").startswith(
        f"close second: {first_eligible['name']}"
    )


def test_eligibility_reasons_in_the_ranking(settings):
    """Every reason a commit author can't be assigned, worded for the agent to quote."""
    init_tracker_db(settings.tracker_db)
    init_git_db(settings.git_db)
    conn = sqlite3.connect(settings.tracker_db)
    with conn:
        conn.executemany(
            "INSERT INTO users VALUES (?,?,?,?,NULL,NULL,?)",
            [
                ("U1", "Left", "left@acme.example", "writer", 0),
                ("U2", "Boss", "boss@acme.example", "manager", 1),
                ("U3", "Writer", "writer@acme.example", "writer", 1),
            ],
        )
    conn.close()
    path = "analytics/reports/x.md"
    names = ["left", "boss", "stranger", "writer"]
    write_commits(
        settings.git_db,
        [Commit(n, n.title(), f"{n}@acme.example", NOW, "Update", (path,)) for n in names],
    )
    tools = {t.name: t for t in build_tools(settings, now=lambda: NOW)}
    url = "https://docs.acme.example/analytics/reports/x"
    found = {
        c["name"]: (c["eligible"], c["user_id"], c["ineligible_reason"])
        for c in jcall(tools, "rank_doc_owners", page_url=url)["candidates"]
    }
    assert found == {
        "Left": (False, "U1", "inactive in the tracker"),
        "Boss": (False, "U2", "manager, not a writer"),
        "Stranger": (False, None, "not a tracker user"),
        "Writer": (True, "U3", None),
    }
