"""The docs site and the feedback endpoint."""

import pytest
from fastapi.testclient import TestClient

from docs_triage.clients.tracker import MockTrackerClient
from docs_triage.seed import people as p
from webapp.app import create_app
from webapp_helpers import ReplyAgent

PAGE = "/docs/analytics/reports/schedule-reports"
FEEDBACK = {
    "page_url": "https://docs.acme.example/analytics/reports/schedule-reports",
    "rating": "down",
    "comment": "Step 4 is wrong",
    "submitter_email": "r@reader.example",
}


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings, ReplyAgent)) as client:
        yield client


def test_health(client):
    assert client.get("/healthz").json() == {"status": "ok"}


def test_home_lists_products_and_pages(client):
    html = client.get("/").text
    for name in p.PRODUCT_NAMES.values():
        assert f"<h2>{name}</h2>" in html
    assert f'<a href="{PAGE}">Schedule reports</a>' in html


def test_docs_page_with_widget_and_presets(client):
    html = client.get(PAGE).text
    assert "<h1>Schedule reports</h1>" in html
    assert "<strong>Delivery schedule</strong>" in html
    assert f'data-page-url="{FEEDBACK["page_url"]}"' in html
    assert "m.fischer@northwind-bank.example" in html  # s1's preset
    assert "lena.hoffmann@acme.example" in html  # e2's preset
    assert "julia.weber@acme.example" not in html  # s5 belongs to another page


def test_docs_tables_are_rendered(client):
    assert "<table>" in client.get("/docs/data-platform/datasets/configure-dataset-refresh").text


@pytest.mark.parametrize("path", ["/docs/analytics/reports/nope", "/docs/analytics/reports"])
def test_unknown_docs_page_is_404(client, path):
    assert client.get(path).status_code == 404


def test_feedback_creates_a_new_item(client, settings):
    response = client.post("/api/feedback", json=FEEDBACK)
    assert response.status_code == 201 and response.json() == {"item_id": "FB-24817"}
    item = MockTrackerClient(settings.tracker_db).get_feedback_item("FB-24817")
    assert item["status"] == "New" and item["assignee"] is None
    assert {k: item[k] for k in FEEDBACK} == FEEDBACK


@pytest.mark.parametrize(
    "url", ["https://other.example/a/b/c", "https://docs.acme.example/analytics/reports/nope"]
)
def test_feedback_on_a_bad_url_creates_nothing(client, settings, url):
    response = client.post("/api/feedback", json={**FEEDBACK, "page_url": url})
    assert response.status_code == 400 and response.json()["detail"]
    assert MockTrackerClient(settings.tracker_db).get_feedback_item("FB-24817") is None


def test_feedback_validates_the_rating(client):
    assert client.post("/api/feedback", json={**FEEDBACK, "rating": "meh"}).status_code == 422
