"""The triage queue, the item page, analysis-only runs, and reset."""

import re
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from docs_triage import runner
from docs_triage.agent import build_agent
from docs_triage.clients.tracker import MockTrackerClient
from docs_triage.seed import people as p
from fakes import scripted
from test_webapp_site import FEEDBACK
from webapp.app import create_app
from webapp_helpers import BlockingAgent, ReplyAgent, sse_events

SCRIPT = "<script>alert(1)</script>"
ESCAPED = "&lt;script&gt;alert(1)&lt;/script&gt;"


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings, ReplyAgent)) as client:
        yield client


def test_queue_lists_items_newest_first(client, settings):
    client.post("/api/feedback", json=FEEDBACK)
    html = client.get("/queue").text
    ids = re.findall(r'href="/queue/(FB-\d+)"', html)
    assert ids == [i["id"] for i in MockTrackerClient(settings.tracker_db).list_items()]
    assert ids[0] == "FB-24817" and len(ids) == 19
    assert "Priya Raman" in html and "In Progress" in html


def test_item_page(client):
    html = client.get("/queue/FB-24803").text
    assert "The difference between a retry and a rerun is confusing" in html  # reader's comment
    assert "<strong>Suggested fix:</strong>" in html  # the note, rendered
    assert "Rachel Stein" in html and "Ravi Menon" in html  # followers
    assert re.search(r"set assignee to\s+<strong>Hannah Brooks</strong>", html)  # history
    assert 'data-item-id="FB-24803"' in html and "Re-check owner" in html


def test_item_id_in_any_form(client):
    assert client.get("/queue/fb-24803").status_code == 200


def test_html_from_readers_and_agents_is_shown_as_text(client, settings):
    item_id = client.post("/api/feedback", json={**FEEDBACK, "comment": SCRIPT}).json()["item_id"]
    MockTrackerClient(settings.tracker_db).post_comment(item_id, "USR-1000", f"Note {SCRIPT}", [])
    html = client.get(f"/queue/{item_id}").text
    assert SCRIPT not in html
    assert html.count(ESCAPED) == 2
    assert SCRIPT not in client.get("/queue").text


def test_script_links_in_notes_are_not_links(client, settings):
    note = "[click](javascript:alert(1))"
    MockTrackerClient(settings.tracker_db).post_comment("FB-24803", "USR-1000", note, [])
    assert 'href="javascript:' not in client.get("/queue/FB-24803").text


@pytest.mark.parametrize("path", ["/queue/FB-999999", "/queue/banana"])
def test_unknown_item_page_links_back_to_the_queue(client, path):
    response = client.get(path)
    assert response.status_code == 404
    assert '<a href="/queue">Back to the triage queue</a>' in response.text


def test_unknown_docs_page_links_home(client):
    response = client.get("/docs/analytics/reports/nope")
    assert response.status_code == 404
    assert '<a href="/">Back to the documentation</a>' in response.text


def test_analysis_only_changes_nothing(settings):
    model = scripted(
        ("get_feedback_item", {"item_id": "FB-24796"}),
        ("reassign_item", {"item_id": "FB-24796", "assignee_user_id": p.HANNAH}),  # must not work
        ("post_comment", {"item_id": "FB-24796", "body": "x", "mention_user_ids": []}),
        "Hannah Brooks should own it.",
    )
    tracker = MockTrackerClient(settings.tracker_db)
    with TestClient(
        create_app(
            settings, lambda mode: build_agent(settings, model=model, read_only=mode == "analysis")
        )
    ) as client:
        before = tracker.get_feedback_item("FB-24796"), tracker.get_history("FB-24796")
        response = client.post("/api/items/FB-24796/run?mode=analysis")
        assert sse_events(response.text)[-1][1]["text"] == "Hannah Brooks should own it."
        after = tracker.get_feedback_item("FB-24796"), tracker.get_history("FB-24796")
    assert before == after and before[0]["assignee"]["id"] == p.MARCUS


def test_item_page_links_to_the_last_trace(client, monkeypatch):
    async def trace_url(run_id):
        return "https://smith.example/run/1"

    monkeypatch.setattr(runner, "_trace_url", trace_url)
    assert "smith.example" not in client.get("/queue/FB-24803").text
    client.post("/api/items/FB-24803/run?mode=analysis")
    assert 'href="https://smith.example/run/1"' in client.get("/queue/FB-24803").text
    client.post("/api/reset")
    assert "smith.example" not in client.get("/queue/FB-24803").text


def test_reset_restores_the_seeded_backlog(client, settings):
    client.post("/api/feedback", json=FEEDBACK)
    assert client.post("/api/reset").status_code == 200
    items = MockTrackerClient(settings.tracker_db).list_items()
    assert len(items) == 18 and "FB-24817" not in {i["id"] for i in items}
    assert client.post("/api/items/FB-24803/run").status_code == 200  # the lock is free


def test_reset_is_refused_during_a_run(settings):
    agent = BlockingAgent()
    with (
        TestClient(create_app(settings, lambda mode: agent)) as client,
        ThreadPoolExecutor(1) as pool,
    ):
        client.post("/api/feedback", json=FEEDBACK)
        run = pool.submit(client.post, "/api/items/FB-24817/run")
        assert agent.started.wait(5)
        response = client.post("/api/reset")
        agent.release.set()
        run.result()
        assert response.status_code == 409
        assert response.json() == {"detail": "another run is in progress"}
    assert MockTrackerClient(settings.tracker_db).get_feedback_item("FB-24817") is not None


def test_note_sections_are_not_swallowed_by_the_fix_list(client):
    """Markdown reads an unindented line after a list item as part of that item."""
    html = client.get("/queue/FB-24803").text
    fix_list = html.split("Suggested fix:")[1].split("</ul>")[0]
    assert "<li>" in fix_list and "Why you" not in fix_list
    assert "<strong>Why you:</strong>" in html and "<strong>Confidence:</strong>" in html


def test_images_in_notes_are_not_loaded(client, settings):
    """A note can quote a reader, and an image link would tell its host who opened the page."""
    note = "![x](https://tracker.example/pixel.gif)"
    MockTrackerClient(settings.tracker_db).post_comment("FB-24803", "USR-1000", note, [])
    assert "<img" not in client.get("/queue/FB-24803").text


def test_new_item_can_be_triaged_from_its_page(client):
    """Its first run may have failed or been refused."""
    client.post("/api/feedback", json=FEEDBACK)
    assert 'id="triage"' in client.get("/queue/FB-24817").text
    assert 'id="triage"' not in client.get("/queue/FB-24803").text  # already assigned
