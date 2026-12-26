"""Scenario cases: integrity of the dataset source, and world facts the new edge cases rely on."""

import json

from evals.cases import CASES, DATASET_NAME, REPLAY_DATASET_NAME, example_id
from evals.checks import CODE_CHECKS
from evals.judges import JUDGE_QUESTIONS

from docs_triage.seed import people as p
from docs_triage.seed.build import build_all
from docs_triage.tools import build_tools

BY_ID = {c.id: c for c in CASES}


def test_case_ids_unique_and_keys_known():
    assert DATASET_NAME == "docs-triage-scenarios" and REPLAY_DATASET_NAME == "docs-triage-replay"
    assert len({c.id for c in CASES}) == len(CASES) == 12
    for c in CASES:
        keys = [a["key"] for a in c.assertions]
        assert len(keys) == len(set(keys)), c.id
        assert set(keys) <= set(CODE_CHECKS) | set(JUDGE_QUESTIONS), c.id
        assert "status_checked_first" in keys and all(a["comment"] for a in c.assertions), c.id


def test_inputs_schema():
    for c in CASES:
        i = c.inputs
        assert (
            set(i) == {"case_id", "feedback", "item_id", "message", "wiki_triager"}
            and i["case_id"] == c.id
        )
        assert (i["feedback"] is None) != (i["item_id"] is None), c.id  # new item xor existing item
        if i["feedback"]:
            assert set(i["feedback"]) == {"page_url", "rating", "comment", "submitter_email"}
            assert "{item_id}" in i["message"]
    assert BY_ID["s8"].inputs["message"].startswith("Don't change anything")
    assert (
        BY_ID["r1"].inputs["wiki_triager"]
        == "Current triager: Ahmed Saleh (ahmed.saleh@acme.example)"
    )


def test_triager_tagged_wherever_the_agent_writes_with_the_usual_triager():
    """A rule that must always hold: every case that triages with Ingrid as triager mentions Ingrid."""
    for c in CASES:
        if c.id in {"s7", "s8", "r1", "r2"}:
            continue
        a = next(a for a in c.assertions if a["key"] == "triager_tagged")
        assert a["user_id"] == p.INGRID, c.id


def test_every_judge_question_and_check_is_used():
    used = {a["key"] for c in CASES for a in c.assertions}
    assert used == set(CODE_CHECKS) | set(JUDGE_QUESTIONS)


def test_example_ids_stable():
    assert example_id("s1") == example_id("s1") != example_id("s2")


def test_edge_case_world_facts(settings):
    build_all(settings)
    tools = {t.name: t for t in build_tools(settings)}

    def rank(case_id):
        url = BY_ID[case_id].inputs["feedback"]["page_url"]
        return json.loads(tools["rank_doc_owners"].invoke({"page_url": url}))

    def top_eligible(case_id):
        return next(c["user_id"] for c in rank(case_id)["candidates"] if c["eligible"])

    assert top_eligible("e1") == p.GRACE and not rank("e1")["low_confidence"]
    assert top_eligible("e2") == p.PRIYA and not rank("e2")["low_confidence"]
    assert "error" in json.loads(tools["find_user"].invoke({"email": "lena.hoffmann@acme.example"}))


def test_assignment_cases_cover_manager_and_exact_followers():
    """These rules must always hold wherever the agent assigns a writer: the manager follows,
    and nobody else does unless the case says so."""
    for c in CASES:
        keys = {a["key"] for a in c.assertions}
        if "assigned_to" in keys:
            assert {"manager_follows", "followers_exactly"} <= keys, c.id
