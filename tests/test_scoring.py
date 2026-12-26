import itertools
import json
import re
from datetime import UTC, datetime, timedelta

import pytest
from docs_triage.scoring import rank_owners

from docs_triage.clients.git_host import Commit

NOW = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
F = "p/dir/page.md"
S = "p/dir/other.md"
_sha = itertools.count()


def mk(author, days_ago, *files):
    return Commit(
        sha=f"{next(_sha):040x}",
        author_name=author.title(),
        author_email=f"{author}@x",
        authored_at=NOW - timedelta(days=days_ago),
        message="Updated topic",
        files=tuple(files),
    )


def active(_email):
    return NOW


def by_email(r):
    return {c.email: c for c in r.candidates}


def test_formula_values():
    cs = [mk("a", 0, F), mk("a", 180, F), mk("b", 180, F), mk("b", 0, S)]
    r = rank_owners(F, cs, active, NOW)
    a, b = by_email(r)["a@x"], by_email(r)["b@x"]
    assert a.frequency == 1.0 and b.frequency == 0.5
    assert a.recency == pytest.approx(1.0) and b.recency == pytest.approx(0.5)
    assert a.folder == 0.0 and b.folder == pytest.approx(1.0)
    assert a.score == pytest.approx(0.40 + 0.35) and b.score == pytest.approx(0.20 + 0.175 + 0.25)
    assert (a.file_commits, a.folder_commits, b.file_commits, b.folder_commits) == (2, 0, 1, 1)


def test_bulk_commits_excluded():
    others = [f"p/other{i}.md" for i in range(30)]
    cs = [mk("a", 0, F, *others[:25]), mk("b", 0, F, *others[:24])]  # 26 files vs 25 files
    r = rank_owners(F, cs, active, NOW)
    assert [c.email for c in r.candidates] == ["b@x"]
    assert r.candidates[0].file_commits == 1


def test_author_emails_case_folded():
    r = rank_owners(F, [mk("A", 0, F), mk("a", 10, F)], active, NOW)
    assert [c.email for c in r.candidates] == ["a@x"]
    assert r.candidates[0].file_commits == 2


def test_close_second_flag():
    # b's last commit 40 days ago -> recency 0.857 -> gap ~0.05
    close = rank_owners(F, [mk("a", 0, F), mk("b", 40, F)], active, NOW)
    assert close.low_confidence and close.low_confidence_reason.startswith("close second")
    assert "B" in close.low_confidence_reason
    # a: f=1, r=1 -> 0.75; b: f=0.5, r=0.5 -> 0.375
    clear = rank_owners(F, [mk("a", 0, F), mk("a", 5, F), mk("b", 180, F)], active, NOW)
    assert not clear.low_confidence and clear.low_confidence_reason is None


def test_inactive_top_flag():
    cs = [mk("a", 130, F)]
    stale = rank_owners(F, cs, lambda e: NOW - timedelta(days=121), NOW)
    assert stale.low_confidence and "120 days" in stale.low_confidence_reason
    fresh = rank_owners(F, cs, lambda e: NOW - timedelta(days=119), NOW)
    assert not fresh.low_confidence
    never = rank_owners(F, cs, lambda e: None, NOW)
    assert never.low_confidence


def test_no_history_is_low_confidence():
    r = rank_owners(F, [], lambda e: None, NOW)
    assert (
        r.candidates == [] and r.low_confidence and "no commit history" in r.low_confidence_reason
    )


def test_max_five_candidates_sorted():
    cs = [mk(name, 0, F) for i, name in enumerate("abcdefg") for _ in range(i + 1)]
    r = rank_owners(F, cs, active, NOW)
    assert len(r.candidates) == 5
    assert [c.email for c in r.candidates] == ["g@x", "f@x", "e@x", "d@x", "c@x"]
    scores = [c.score for c in r.candidates]
    assert scores == sorted(scores, reverse=True)


def test_to_dict_is_json_serialisable():
    r = rank_owners(F, [mk("a", 3, F), mk("a", 20, S)], active, NOW)
    d = json.loads(json.dumps(r.to_dict()))
    c = d["candidates"][0]
    assert d["repo_path"] == F
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", c["last_file_commit"])
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", c["last_repo_commit"])
    assert "commits" in c["explanation"]


def test_flags_ignore_ineligible_candidates():
    # Raw: a 0.75, b 0.70 (close second), c 0.51. But a can't be assigned.
    cs = [mk("a", 0, F), mk("b", 40, F), mk("c", 300, F)]
    elig = {"a@x": ("U-A", "inactive in the tracker"), "b@x": ("U-B", None), "c@x": ("U-C", None)}
    r = rank_owners(F, cs, active, NOW, eligibility=lambda e: elig[e])
    a, b = by_email(r)["a@x"], by_email(r)["b@x"]
    assert (
        r.candidates[0] is a and not a.eligible and a.ineligible_reason == "inactive in the tracker"
    )
    assert b.eligible and b.user_id == "U-B" and b.ineligible_reason is None
    assert not r.low_confidence, r.low_confidence_reason  # b vs c is not close
    assert rank_owners(F, cs, active, NOW).low_confidence  # without eligibility: raw close second


def test_inactivity_checked_on_top_eligible():
    cs = [mk("a", 0, F), mk("a", 1, F), mk("b", 150, F)]
    elig = {"a@x": (None, "not a tracker user"), "b@x": ("U-B", None)}
    last = {"a@x": NOW, "b@x": NOW - timedelta(days=150)}
    r = rank_owners(F, cs, lambda e: last[e], NOW, eligibility=lambda e: elig[e])
    assert r.low_confidence and r.low_confidence_reason.startswith("B has no commits")


def test_no_eligible_candidates_is_low_confidence():
    r = rank_owners(
        F, [mk("a", 0, F)], active, NOW, eligibility=lambda e: (None, "not a tracker user")
    )
    assert r.low_confidence and "no eligible writer" in r.low_confidence_reason
