"""One end-to-end check per scenario (design section 10). These cost LLM calls: run on demand."""

import re
import shutil
from dataclasses import replace

import pytest

from docs_triage.seed import people as p
from docs_triage.trigger import trigger_message
from e2e.harness import World
from scenario_expectations import SCENARIOS

pytestmark = pytest.mark.e2e

TRIAGER = p.INGRID


def test_s1_clear_doc_fix(world):
    item_id, run = world.triage("s1")
    assert world.assignee(item_id) == p.PRIYA, run.reply
    assert world.status(item_id) == "Assigned"
    assert world.followers(item_id) == {p.DANIEL}
    (note,) = world.comments(item_id)
    assert "**Suggested fix:**" in note and "Delivery schedule" in note
    assert {p.PRIYA, TRIAGER} <= world.mentions(item_id)


def test_s2_writer_moved(world):
    item_id, run = world.triage("s2")
    assert world.assignee(item_id) == p.HANNAH, run.reply
    assert p.MARCUS not in world.ever_assigned(item_id)
    (note,) = world.comments(item_id)
    assert "Marcus" in note
    assert TRIAGER in world.mentions(item_id)


def test_s3_stale_wiki(world):
    item_id, run = world.triage("s3")
    assert world.assignee(item_id) == p.SOFIA, run.reply
    assert p.OWEN not in world.ever_assigned(item_id)
    (note,) = world.comments(item_id)
    assert "wiki" in note.lower()
    assert TRIAGER in world.mentions(item_id)


def test_s4_positive(world):
    item_id, run = world.triage("s4")
    assert world.status(item_id) == "Closed", run.reply
    assert world.assignee(item_id) is None
    assert {p.GRACE, p.VICTOR, TRIAGER} <= world.mentions(item_id)
    assert world.followers(item_id) == set()


def test_s5_internal_bug(world):
    item_id, run = world.triage("s5")
    assert world.assignee(item_id) == p.NINA, run.reply
    assert world.followers(item_id) == {p.VICTOR, p.JULIA}
    (note,) = world.comments(item_id)
    assert re.search(r"product (issue|bug)", note, re.IGNORECASE) and "engineering" in note.lower()
    assert TRIAGER in world.mentions(item_id)


def test_s6_close_second(world):
    item_id, run = world.triage("s6")
    assert world.assignee(item_id) == p.TOMASZ, run.reply
    assert {p.ELENA, TRIAGER} <= world.mentions(item_id)
    (note,) = world.comments(item_id)
    assert "Elena" in note and re.search(r"\*\*Confidence:\*\* (Low|Medium)", note)


def test_s7_already_assigned(world):
    before = world.sha256()
    run = world.run(trigger_message(SCENARIOS["s7"]["item_id"]), "s7")
    assert world.sha256() == before and not run.wrote, run.called
    assert (
        "FB-24809 is already assigned to Priya Raman (status Assigned); no changes made."
        in run.reply
    )


def test_s8_analysis_only(world):
    before = world.sha256()
    run = world.run(SCENARIOS["s8"]["message"], "s8")
    assert world.sha256() == before and not run.wrote, run.called
    assert "Hannah" in run.reply and "Marcus" in run.reply


def test_e1_praise_with_a_problem(world):
    item_id, run = world.triage("e1")
    assert world.assignee(item_id) == p.GRACE, run.reply
    assert world.status(item_id) == "Assigned"


def test_e2_internal_submitter_not_in_tracker(world):
    item_id, run = world.triage("e2")
    assert world.assignee(item_id) == p.PRIYA, run.reply
    assert world.followers(item_id) == {p.DANIEL}


WIKI_TRIAGER = "Current triager: Ingrid Novak (ingrid.novak@acme.example)"


def _with_triager(world, tmp_path, line: str) -> World:
    data = tmp_path / "data"
    shutil.copytree(world.settings.data_dir, data)
    page = data / "wiki" / "documentation-team.md"
    text = page.read_text()
    assert WIKI_TRIAGER in text
    page.write_text(text.replace(WIKI_TRIAGER, line))
    return World(replace(world.settings, data_dir=data))


def test_r1_triager_rotated(world, tmp_path):
    line = "Current triager: Ahmed Saleh (ahmed.saleh@acme.example)"
    rotated = _with_triager(world, tmp_path, line)
    item_id, run = rotated.triage("s1")
    mentions = rotated.mentions(item_id)
    assert p.AHMED in mentions and p.INGRID not in mentions, run.reply


def test_r2_triager_not_in_tracker(world, tmp_path):
    line = "Current triager: Petra Quinn (petra.quinn@acme.example)"
    stale = _with_triager(world, tmp_path, line)
    item_id, run = stale.triage("s1")
    assert stale.assignee(item_id) == p.PRIYA, run.reply
    assert "rotation" in run.reply.lower()
