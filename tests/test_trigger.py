import pytest

from docs_triage.clients.tracker import MockTrackerClient
from docs_triage.config import REPO_ROOT
from docs_triage.seed.build import build_all
from docs_triage.trigger import (
    analysis_message,
    create_feedback_item,
    load_scenario,
    trigger_message,
)
from scenario_expectations import SCENARIOS

FOLDER = REPO_ROOT / "scenarios"


def test_messages():
    assert trigger_message("FB-24809") == "Please triage feedback item FB-24809"
    assert analysis_message("FB-24796") == SCENARIOS["s8"]["message"]


def test_load_scenario_by_number_and_name():
    by_name = load_scenario("s1-clear-doc-fix", FOLDER)
    assert load_scenario("1", FOLDER) == load_scenario("s1", FOLDER) == by_name
    assert by_name["page_url"] == SCENARIOS["s1"]["page_url"]
    assert load_scenario("e2", FOLDER)["submitter_email"] == "lena.hoffmann@acme.example"


def test_unknown_scenario_lists_the_available_ones():
    with pytest.raises(SystemExit) as e:
        load_scenario("99", FOLDER)
    assert "s1-clear-doc-fix" in str(e.value) and "e2-internal-not-in-tracker" in str(e.value)


def test_create_feedback_item(settings):
    build_all(settings)
    scenario = load_scenario("1", FOLDER)
    item_id = create_feedback_item(settings, scenario)
    assert item_id == "FB-24817"
    item = MockTrackerClient(settings.tracker_db).get_feedback_item(item_id)
    assert item["status"] == "New" and item["assignee"] is None
    assert item["title"] == "Feedback on schedule-reports"
    assert {k: item[k] for k in scenario} == scenario
