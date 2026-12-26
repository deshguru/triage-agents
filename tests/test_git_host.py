from datetime import UTC, datetime, timedelta

import pytest

from docs_triage.clients.git_host import Commit, MockGitHostClient, init_git_db, write_commits

NOW = datetime(2026, 12, 12, tzinfo=UTC)
F = "product/dir/page.md"
SIB = "product/dir/sibling.md"


def commit(sha, email, days_ago, files):
    return Commit(
        sha,
        email.split("@")[0].title(),
        email,
        NOW - timedelta(days=days_ago),
        "Updated",
        tuple(files),
    )


@pytest.fixture
def git(tmp_path):
    db = tmp_path / "git_host.db"
    init_git_db(db)
    write_commits(
        db,
        [
            commit("a1", "a@x", 10, [F]),
            commit("a2", "a@x", 5, [SIB]),
            commit("b1", "B@x", 1, [f"product/other/f{i}.md" for i in range(30)]),
        ],
    )
    return MockGitHostClient(db)


def test_commits_touching_file_and_dir(git):
    assert [c.sha for c in git.commits_touching(F)] == ["a1"]
    assert sorted(c.sha for c in git.commits_touching("product/dir")) == ["a1", "a2"]
    bulk = git.commits_touching("product/other")
    assert len(bulk) == 1 and len(bulk[0].files) == 30
    assert bulk[0].authored_at.tzinfo is not None


def test_dir_query_does_not_match_prefix_siblings(git):
    write_commits(git.db_path, [commit("c1", "c@x", 2, ["product/dir-two/x.md"])])
    assert "c1" not in {c.sha for c in git.commits_touching("product/dir")}


def test_last_commit_at_case_insensitive(git):
    assert git.last_commit_at("A@X") == NOW - timedelta(days=5)
    assert git.last_commit_at("b@x") == NOW - timedelta(days=1)


def test_last_commit_at_unknown(git):
    assert git.last_commit_at("nobody@x") is None
