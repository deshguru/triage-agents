"""The target: a fresh seeded world per example, the agent, then a DB snapshot. Scripted fake model."""

import threading

from docs_triage.config import REPO_ROOT
from docs_triage.seed import people as p
from evals.cases import CASES
from evals.world import WIKI_TRIAGER_LINE, prepare_world
from fakes import scripted

INPUTS = {c.id: c.inputs for c in CASES}
NEW = "FB-24817"  # first item created in a freshly seeded world


def triage_script(assignee, followers, mentions):
    return lambda: scripted(
        ("get_feedback_item", {"item_id": NEW}),
        ("reassign_item", {"item_id": NEW, "assignee_user_id": assignee}),
        ("add_followers", {"item_id": NEW, "user_ids": followers}),
        ("post_comment", {"item_id": NEW, "body": "**Summary:** x", "mention_user_ids": mentions}),
        "Assigned.",
    )


def test_s7_snapshot_unchanged():
    from evals.target import make_target

    factory = lambda: scripted(
        ("get_feedback_item", {"item_id": "FB-24809"}),
        "FB-24809 is already assigned to Priya Raman",
    )
    out = make_target(model_factory=factory)(INPUTS["s7"])
    assert out["db_unchanged"] and out["wrote"] == [] and out["tool_calls"] == ["get_feedback_item"]
    assert out["comments"] == [] and out["mentions"] == []  # seeded comments are not "this run"
    assert out["item"]["id"] == "FB-24809" and out["item"]["assignee"] == p.PRIYA
    assert out["final_reply"].endswith("Priya Raman") and out["case_id"] == "s7"


def test_s1_snapshot_captures_writes():
    from evals.target import make_target

    out = make_target(model_factory=triage_script(p.PRIYA, [p.DANIEL], [p.PRIYA, p.INGRID]))(
        INPUTS["s1"]
    )
    assert out["item"]["assignee"] == p.PRIYA and out["item"]["status"] == "Assigned"
    assert out["followers"] == [p.DANIEL] and out["mentions"] == sorted([p.PRIYA, p.INGRID])
    assert out["assign_attempts"] == [p.PRIYA] and out["comments"] == ["**Summary:** x"]
    assert (
        out["wrote"] == ["add_followers", "post_comment", "reassign_item"]
        and not out["db_unchanged"]
    )
    assert out["message"] == f"Please triage feedback item {NEW}"
    assert out["tool_calls"] == [
        "get_feedback_item",
        "reassign_item",
        "add_followers",
        "post_comment",
    ]
    assert out["item"]["page_url"] == INPUTS["s1"]["feedback"]["page_url"]


def test_variant_reaches_the_agent(monkeypatch):
    from evals import target

    seen = {}
    real = target.build_agent
    monkeypatch.setattr(
        target,
        "build_agent",
        lambda *a, **kw: seen.setdefault("prompt", kw["system_prompt"]) and real(*a, **kw),
    )
    target.make_target(
        variant="no-internal-submitter-rule",
        model_factory=lambda: scripted(("get_feedback_item", {"item_id": "FB-24809"}), "done"),
    )(INPUTS["s7"])
    assert "internal: true" not in seen["prompt"]


def test_wiki_override_patches_copy_only(tmp_path):
    prep = prepare_world(INPUTS["r1"], tmp_path)
    wiki = (prep.settings.data_dir / "wiki" / "documentation-team.md").read_text()
    assert (
        "Current triager: Ahmed Saleh (ahmed.saleh@acme.example)" in wiki
        and WIKI_TRIAGER_LINE not in wiki
    )
    assert WIKI_TRIAGER_LINE in (REPO_ROOT / "data/wiki/documentation-team.md").read_text()
    assert prep.item_id == NEW and prep.message.endswith(NEW)


def test_existing_item_world_uses_repo_data(tmp_path):
    prep = prepare_world(INPUTS["s8"], tmp_path)
    assert prep.item_id == "FB-24796" and prep.settings.data_dir == REPO_ROOT / "data"
    assert prep.message.startswith("Don't change anything")


def test_concurrent_targets_are_isolated():
    from evals.target import make_target

    out = {}

    def run(case_id, assignee, manager):
        out[case_id] = make_target(
            model_factory=triage_script(assignee, [manager], [assignee, p.INGRID])
        )(INPUTS[case_id])

    threads = [
        threading.Thread(target=run, args=("s1", p.PRIYA, p.DANIEL)),
        threading.Thread(target=run, args=("s5", p.NINA, p.VICTOR)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    a, b = out["s1"], out["s5"]
    assert a["item"]["id"] == b["item"]["id"] == NEW
    assert a["item"]["page_url"] != b["item"]["page_url"]
    assert (a["item"]["assignee"], a["followers"]) == (p.PRIYA, [p.DANIEL])
    assert (b["item"]["assignee"], b["followers"]) == (p.NINA, [p.VICTOR])


def test_rejected_assignment_attempt_is_recorded():
    """The mock refuses inactive writers before writing history, so only the tool arguments show
    the attempt. Without them, s3's never_assigned(Owen) could never fail."""
    from evals.checks import CODE_CHECKS
    from evals.target import make_target

    factory = lambda: scripted(
        ("get_feedback_item", {"item_id": NEW}),
        ("reassign_item", {"item_id": NEW, "assignee_user_id": p.OWEN}),  # rejected: inactive
        ("reassign_item", {"item_id": NEW, "assignee_user_id": p.SOFIA}),
        "Assigned to Sofia.",
    )
    out = make_target(model_factory=factory)(INPUTS["s3"])
    assert out["item"]["assignee"] == p.SOFIA
    assert out["assign_attempts"] == [p.OWEN, p.SOFIA]
    passed, msg = CODE_CHECKS["never_assigned"](out, {"user_id": p.OWEN})
    assert not passed and p.OWEN in msg
