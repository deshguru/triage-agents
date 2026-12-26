import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from docs_triage.clients.docs_site import MockDocsSiteClient
from docs_triage.clients.git_host import MockGitHostClient
from docs_triage.clients.tracker import MockTrackerClient
from docs_triage.clients.wiki import MockWikiClient
from docs_triage.config import REPO_ROOT, load_settings
from docs_triage.scoring import BULK_COMMIT_FILE_LIMIT, rank_owners
from docs_triage.seed import people as p
from docs_triage.seed.build import build_all
from docs_triage.urlmap import repo_dir, url_to_repo_path
from scenario_expectations import SCENARIOS

NOW = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
REPO_SETTINGS = load_settings({})


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    settings = load_settings({"TRIAGE_DB_DIR": str(tmp_path_factory.mktemp("db"))})
    build_all(settings, now=NOW)
    return settings


def ranking(settings, key):
    gh = MockGitHostClient(settings.git_db)
    path = url_to_repo_path(SCENARIOS[key]["page_url"])
    return rank_owners(path, gh.commits_touching(repo_dir(path)), gh.last_commit_at, NOW)


def rows(db, sql, params=()):
    conn = sqlite3.connect(db)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


@pytest.mark.parametrize("key", ["s1", "s2", "s3", "s4", "s5", "e1", "e2"])
def test_scenario_ranking(seeded, key):
    r = ranking(seeded, key)
    assert r.candidates[0].email == SCENARIOS[key]["expected_top_email"]
    assert not r.low_confidence, r.low_confidence_reason
    assert r.candidates[0].score - r.candidates[1].score > 0.10


def test_scenario_assignees_are_eligible(seeded):
    tracker = MockTrackerClient(seeded.tracker_db)
    for sc in SCENARIOS.values():
        writer = sc.get("expected_assignee_id") or sc.get("writer_id")
        if writer:
            user = tracker.get_user(writer)
            assert (
                user["active"]
                and user["role"] == "writer"
                and user["manager_id"] == sc["manager_id"]
            )


def test_s3_departed_writer_never_top(seeded):
    r = ranking(seeded, "s3")
    assert r.candidates[0].email != p.EMAIL[p.OWEN]
    assert p.EMAIL[p.OWEN] in {c.email for c in r.candidates}
    assert MockTrackerClient(seeded.tracker_db).get_user(p.OWEN)["active"] is False
    last = MockGitHostClient(seeded.git_db).last_commit_at(p.EMAIL[p.OWEN])
    assert NOW - last > timedelta(days=275)


def test_bulk_commit_present_and_excluded(seeded):
    sizes = rows(seeded.git_db, "SELECT count(*) FROM commit_files GROUP BY sha")
    assert any(n > BULK_COMMIT_FILE_LIMIT for (n,) in sizes)
    tomasz = next(c for c in ranking(seeded, "s1").candidates if c.email == p.EMAIL[p.TOMASZ])
    assert tomasz.file_commits == 2


def test_no_new_items_and_max_id(seeded):
    assert rows(seeded.tracker_db, "SELECT count(*) FROM feedback_items WHERE status='New'") == [
        (0,)
    ]
    ids = [r[0] for r in rows(seeded.tracker_db, "SELECT id FROM feedback_items")]
    assert max(int(i.split("-")[1]) for i in ids) == 24816
    item = MockTrackerClient(seeded.tracker_db).get_feedback_item("FB-24790")
    assert item["status"] == "Assigned" and item["assignee"] is not None


def test_volume_feels_real(seeded):
    (n_commits,) = rows(seeded.git_db, "SELECT count(*) FROM commits")[0]
    (n_users,) = rows(seeded.tracker_db, "SELECT count(*) FROM users")[0]
    (n_items,) = rows(seeded.tracker_db, "SELECT count(*) FROM feedback_items")[0]
    assert n_commits >= 250 and n_users >= 18 and n_items >= 12


def test_active_writers_recently_active(seeded):
    gh = MockGitHostClient(seeded.git_db)
    for user in p.USERS:
        if user["role"] == "writer" and user["active"]:
            last = gh.last_commit_at(user["email"])
            assert last and NOW - last < timedelta(days=60), user["display_name"]


def test_every_scenario_page_has_docs_file():
    docs = MockDocsSiteClient(REPO_SETTINGS.data_dir / "docs_site")
    for key, sc in SCENARIOS.items():
        if "page_url" in sc:
            assert docs.fetch_page(sc["page_url"]), key


def test_wiki_still_lists_the_writer_who_left():
    assert "Owen Fitzgerald" in MockWikiClient(REPO_SETTINGS.data_dir / "wiki").get_page()


def test_wiki_names_current_triager(seeded):
    page = MockWikiClient(REPO_SETTINGS.data_dir / "wiki").get_page()
    assert "Current triager: Ingrid Novak" in page
    assert MockTrackerClient(seeded.tracker_db).get_user(p.INGRID)["active"] is True


def test_no_real_looking_external_emails():
    assert all(u["email"].endswith("@acme.example") for u in p.USERS)


def test_seed_is_deterministic(tmp_path):
    dumps = []
    for name in ("a", "b"):
        s = load_settings({"TRIAGE_DB_DIR": str(tmp_path / name)})
        build_all(s, now=NOW)
        dumps.append(rows(s.git_db, "SELECT * FROM commits ORDER BY sha"))
    assert dumps[0] == dumps[1]


def test_s7_s8_items_assigned(seeded):
    tracker = MockTrackerClient(seeded.tracker_db)
    for key in ("s7", "s8"):
        item = tracker.get_feedback_item(SCENARIOS[key]["item_id"])
        assert item["assignee"]["id"] == SCENARIOS[key]["assignee_id"] and item["status"] != "New"
    assert tracker.get_feedback_item("FB-24796")["page_url"] == SCENARIOS["s2"]["page_url"]


def test_s2_marcus_active_elsewhere(seeded):
    last = MockGitHostClient(seeded.git_db).last_commit_at(p.EMAIL[p.MARCUS])
    assert NOW - last < timedelta(days=30)
    marcus = next(c for c in ranking(seeded, "s2").candidates if c.email == p.EMAIL[p.MARCUS])
    assert marcus.file_commits == 10 and NOW.date() - marcus.last_file_commit > timedelta(days=400)


def test_s5_submitter_is_internal_user(seeded):
    user = MockTrackerClient(seeded.tracker_db).find_user_by_email(p.EMAIL[p.JULIA])
    assert user["id"] == SCENARIOS["s5"]["submitter_id"] and user["role"] == "support"


def test_s6_close_second(seeded):
    r = ranking(seeded, "s6")
    top, second = r.candidates[0], r.candidates[1]
    assert top.email == p.EMAIL[p.TOMASZ] and second.email == p.EMAIL[p.ELENA]
    assert 0 < top.score - second.score <= 0.10
    assert r.low_confidence and r.low_confidence_reason.startswith("close second")


def test_scenario_files_match_expectations():
    folder = REPO_ROOT / "scenarios"
    assert {f.stem for f in folder.glob("*.json")} == {
        sc["scenario"] for sc in SCENARIOS.values() if "scenario" in sc
    }
    for sc in SCENARIOS.values():
        if "scenario" in sc:
            data = json.loads((folder / f"{sc['scenario']}.json").read_text())
            assert set(data) == {"page_url", "rating", "comment", "submitter_email"}
            assert data["page_url"] == sc["page_url"]


def test_every_product_has_pages_and_a_wiki_section():
    wiki = MockWikiClient(REPO_SETTINGS.data_dir / "wiki").get_page()
    for slug, name in p.PRODUCT_NAMES.items():
        assert len(list((REPO_SETTINGS.data_dir / "docs_site" / slug).rglob("*.md"))) >= 2, slug
        section = wiki.split(f"\n## {name}\n")[1].split("\n## ")[0]
        assert (
            "Team:" in section and "Manager:" in section and "| Writer | Email | Areas |" in section
        )


def test_wiki_places_writers_where_the_scenarios_need_them():
    wiki = MockWikiClient(REPO_SETTINGS.data_dir / "wiki").get_page()
    for writer, product in [
        ("Owen", "Messaging"),
        ("Marcus", "Billing"),
        ("Hannah", "Data Platform"),
    ]:
        assert writer in wiki.split(f"\n## {product}\n")[1].split("\n## ")[0]


def test_every_docs_page_is_in_the_commit_history(seeded):
    """A page nobody has committed to would have no owner to find."""
    root = REPO_SETTINGS.data_dir / "docs_site"
    git = MockGitHostClient(seeded.git_db)
    for page in root.rglob("*.md"):
        assert git.commits_touching(page.relative_to(root).as_posix()), page


def test_reset_script_prints_row_counts(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TRIAGE_DB_DIR", str(tmp_path))
    from scripts.reset import main

    main()
    out = capsys.readouterr().out
    assert "users: 21" in out and "feedback items: 18" in out and "commits: " in out
