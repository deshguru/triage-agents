import sqlite3

import pytest

from docs_triage.clients.tracker import (
    MockTrackerClient,
    TrackerError,
    init_tracker_db,
    normalize_item_id,
)

AGENT, W, W2, D, M, C = "USR-1000", "USR-2001", "USR-2002", "USR-2003", "USR-3001", "USR-4001"
USERS = [
    (AGENT, "Docs Triage Agent", "docs-triage-agent@acme.example", "service", None, None, 1),
    (W, "Wanda Writer", "w.writer@acme.example", "writer", "analytics", M, 1),
    (W2, "Walt Second", "w.second@acme.example", "writer", "analytics", M, 1),
    (D, "Dora Departed", "d.departed@acme.example", "writer", "analytics", M, 0),
    (M, "Max Manager", "m.manager@acme.example", "manager", "analytics", None, 1),
    (C, "Cal Consultant", "c.consultant@acme.example", "consultant", None, None, 1),
]


@pytest.fixture
def client(tmp_path):
    db = tmp_path / "tracker.db"
    init_tracker_db(db)
    with sqlite3.connect(db) as conn:
        conn.executemany("INSERT INTO users VALUES (?,?,?,?,?,?,?)", USERS)
        conn.execute(
            "INSERT INTO feedback_items (id, title, page_url, rating, comment, submitter_email, status,"
            " assignee_id, created_at, updated_at) VALUES ('FB-100','Feedback on page',"
            "'https://docs.acme.example/analytics/reports/p','down','Step 2 is wrong',"
            "'reader@reader.example','New',NULL,'2026-12-01T09:00:00+00:00','2026-12-01T09:00:00+00:00')"
        )
    return MockTrackerClient(db)


def history(client, item_id):
    with sqlite3.connect(client.db_path) as conn:
        return conn.execute(
            "SELECT field, old_value, new_value, actor_id FROM item_history WHERE item_id=? ORDER BY id",
            (item_id,),
        ).fetchall()


def test_normalize_item_id():
    for raw in ["FB-12", "fb-12", "12", " 12 ", "FB-12 "]:
        assert normalize_item_id(raw) == "FB-12"
    for bad in ["ABC-1", "XFB-12", "", "FB-", "FB-12x"]:
        with pytest.raises(ValueError):
            normalize_item_id(bad)


def test_get_item_shape(client):
    item = client.get_feedback_item("fb-100")
    assert item["id"] == "FB-100" and item["status"] == "New" and item["assignee"] is None
    assert item["rating"] == "down" and item["submitter_email"] == "reader@reader.example"
    assert item["followers"] == [] and item["comments"] == [] and item["resolution"] is None


def test_unknown_item(client):
    assert client.get_feedback_item("FB-999") is None
    with pytest.raises(TrackerError, match="not found"):
        client.reassign("FB-999", W, AGENT)


def test_find_user_case_insensitive(client):
    u = client.find_user_by_email(" W.Writer@ACME.example ")
    assert u["id"] == W and u["active"] is True and u["role"] == "writer" and u["manager_id"] == M
    assert client.find_user_by_email("nobody@acme.example") is None
    assert client.get_user(D)["active"] is False


def test_create_item_increments_id(client):
    new_id = client.create_feedback_item(
        title="Feedback on x",
        page_url="https://docs.acme.example/analytics/reports/x",
        rating="up",
        comment="Thanks",
        submitter_email="r@reader.example",
    )
    assert new_id == "FB-101"
    item = client.get_feedback_item(new_id)
    assert item["status"] == "New" and item["assignee"] is None


def test_reassign_writes_history(client):
    client.reassign("FB-100", W, AGENT)
    item = client.get_feedback_item("FB-100")
    assert item["assignee"]["id"] == W and item["status"] == "Assigned"
    assert [h[0] for h in history(client, "FB-100")] == ["assignee_id", "status"]
    assert history(client, "FB-100")[0] == ("assignee_id", None, W, AGENT)


def test_reassign_assigned_item_allowed(client):
    client.reassign("FB-100", W, AGENT)
    client.reassign("FB-100", W2, AGENT)
    assert client.get_feedback_item("FB-100")["assignee"]["id"] == W2
    assignee_rows = [h for h in history(client, "FB-100") if h[0] == "assignee_id"]
    assert assignee_rows[-1][1:3] == (W, W2)


def test_reassign_rejects_closed(client):
    client.close("FB-100", "No action needed", AGENT)
    with pytest.raises(TrackerError, match="closed"):
        client.reassign("FB-100", W, AGENT)


@pytest.mark.parametrize("who", [D, M, C, "USR-9999"])
def test_reassign_rejects_ineligible(client, who):
    with pytest.raises(TrackerError):
        client.reassign("FB-100", who, AGENT)
    assert client.get_feedback_item("FB-100")["assignee"] is None
    assert history(client, "FB-100") == []


def test_add_followers_idempotent(client):
    assert client.add_followers("FB-100", [M, M], AGENT) == [M]
    assert client.add_followers("FB-100", [M], AGENT) == []
    assert [f["id"] for f in client.get_feedback_item("FB-100")["followers"]] == [M]
    assert [h[0] for h in history(client, "FB-100")] == ["follower"]
    with pytest.raises(TrackerError, match="USR-9999"):
        client.add_followers("FB-100", ["USR-9999"], AGENT)


def test_post_comment_stores_mentions(client):
    cid = client.post_comment("FB-100", AGENT, "Hi @Wanda", [W, M])
    with sqlite3.connect(client.db_path) as conn:
        mentions = {
            r[0]
            for r in conn.execute("SELECT user_id FROM comment_mentions WHERE comment_id=?", (cid,))
        }
    assert mentions == {W, M}
    assert client.get_feedback_item("FB-100")["comments"][0]["body"] == "Hi @Wanda"
    with pytest.raises(TrackerError, match="USR-9999"):
        client.post_comment("FB-100", AGENT, "x", ["USR-9999"])
    assert len(client.get_feedback_item("FB-100")["comments"]) == 1


def test_close(client):
    client.close("FB-100", "No action needed - positive feedback", AGENT)
    item = client.get_feedback_item("FB-100")
    assert (
        item["status"] == "Closed" and item["resolution"] == "No action needed - positive feedback"
    )
    assert [h[0] for h in history(client, "FB-100")] == ["status", "resolution"]
    with pytest.raises(TrackerError, match="closed"):
        client.close("FB-100", "again", AGENT)


def test_list_items_newest_first(client):
    new_id = client.create_feedback_item(
        title="Feedback on x",
        page_url="https://docs.acme.example/analytics/reports/x",
        rating="up",
        comment="Thanks",
        submitter_email="r@reader.example",
    )
    client.reassign("FB-100", W, AGENT)
    items = client.list_items()
    assert [i["id"] for i in items] == [new_id, "FB-100"]
    assert set(items[0]) == {"id", "title", "status", "assignee", "created_at"}
    assert items[0]["assignee"] is None and items[0]["status"] == "New"
    assert items[1]["assignee"] == "Wanda Writer" and items[1]["status"] == "Assigned"


def test_list_items_same_second_orders_by_number(client):
    ids = [
        client.create_feedback_item(
            title="t", page_url="u", rating="up", comment="c", submitter_email="r@reader.example"
        )
        for _ in range(3)
    ]
    assert [i["id"] for i in client.list_items()][:3] == ids[::-1]


def test_get_history_names_people(client):
    client.reassign("FB-100", W, AGENT)
    client.add_followers("FB-100", [M], W)
    history = client.get_history("fb-100")
    assert [(h["actor"], h["field"], h["old_value"], h["new_value"]) for h in history] == [
        ("Docs Triage Agent", "assignee", None, "Wanda Writer"),
        ("Docs Triage Agent", "status", "New", "Assigned"),
        ("Wanda Writer", "follower", None, "Max Manager"),
    ]
    assert all(h["changed_at"] for h in history)
    assert client.get_history("FB-999") == []


def test_closed_item_cannot_be_changed(client):
    client.close("FB-100", "No action needed", AGENT)
    with pytest.raises(TrackerError, match="closed"):
        client.post_comment("FB-100", AGENT, "x", [])
    with pytest.raises(TrackerError, match="closed"):
        client.add_followers("FB-100", [M], AGENT)
