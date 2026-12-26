"""Rank the likely owners of a docs page from its commit history. Plain arithmetic, no model.

Three factors: how much of the page an author wrote, how recently they touched it, and how active
they are on the other pages in its folder. Each is scaled to 0-1 and combined with the weights below.
"""

from __future__ import annotations

import posixpath
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime

from docs_triage.clients.git_host import Commit

# --- Tunables -------------------------------------------------------------------------------
W_FREQUENCY = 0.40  # share of the file's commits
W_RECENCY = 0.35  # how recently the author touched the file
W_FOLDER = 0.25  # recent work on sibling files in the same folder
HALF_LIFE_DAYS = 180  # recency decay: a commit 6 months old counts half
BULK_COMMIT_FILE_LIMIT = 25  # commits touching more files than this say nothing about ownership
CLOSE_SECOND_MARGIN = 0.10  # top two within this -> low confidence
INACTIVE_AFTER_DAYS = 120  # top author with no commit anywhere for this long -> low confidence
MAX_CANDIDATES = 5
# ---------------------------------------------------------------------------------------------


@dataclass
class CandidateScore:
    name: str
    email: str
    score: float
    frequency: float
    recency: float
    folder: float
    file_commits: int
    folder_commits: int
    last_file_commit: date | None
    last_repo_commit: date | None
    explanation: str
    user_id: str | None = None  # tracker user id, when an eligibility check was supplied
    eligible: bool = True
    ineligible_reason: str | None = None


@dataclass
class Ranking:
    repo_path: str
    candidates: list[CandidateScore] = field(default_factory=list)
    low_confidence: bool = False
    low_confidence_reason: str | None = None

    def to_dict(self) -> dict:
        def clean(c: CandidateScore) -> dict:
            d = asdict(c)
            for k in ("score", "frequency", "recency", "folder"):
                d[k] = round(d[k], 3)
            for k in ("last_file_commit", "last_repo_commit"):
                d[k] = d[k].isoformat() if d[k] else None
            return d

        return {
            "repo_path": self.repo_path,
            "candidates": [clean(c) for c in self.candidates],
            "low_confidence": self.low_confidence,
            "low_confidence_reason": self.low_confidence_reason,
        }


def _age_days(when: datetime, now: datetime) -> float:
    return max((now - when).total_seconds() / 86400, 0.0)


def _decay(age_days: float) -> float:
    return 0.5 ** (age_days / HALF_LIFE_DAYS)


def rank_owners(
    repo_path: str,
    commits: Iterable[Commit],
    last_activity: Callable[[str], datetime | None],
    now: datetime,
    eligibility: Callable[[str], tuple[str | None, str | None]] | None = None,
) -> Ranking:
    """Rank likely owners of ``repo_path``.

    ``commits``: every commit touching the file's directory. ``last_activity(email)``: the
    author's latest commit anywhere in the repo (bulk commits included).
    ``eligibility(email) -> (user_id, reason_if_not_assignable)``: optional. Ineligible authors
    stay in the list as evidence, but the low-confidence flags only consider eligible ones.
    """
    folder_dir = posixpath.dirname(repo_path)
    names: dict[str, tuple[datetime, str]] = {}  # email -> (latest commit time, display name)
    file_dates: dict[str, list[datetime]] = {}
    folder_weight: dict[str, float] = {}
    folder_count: dict[str, int] = {}

    for c in commits:
        if len(c.files) > BULK_COMMIT_FILE_LIMIT:
            continue
        email = c.author_email.lower()
        touches_file = repo_path in c.files
        touches_sibling = any(
            f != repo_path and posixpath.dirname(f) == folder_dir for f in c.files
        )
        if not (touches_file or touches_sibling):
            continue
        if email not in names or c.authored_at > names[email][0]:
            names[email] = (c.authored_at, c.author_name)
        if touches_file:
            file_dates.setdefault(email, []).append(c.authored_at)
        if touches_sibling:
            folder_weight[email] = folder_weight.get(email, 0.0) + _decay(
                _age_days(c.authored_at, now)
            )
            folder_count[email] = folder_count.get(email, 0) + 1

    if not names:
        return Ranking(repo_path, [], True, "no commit history for this page or its folder")

    max_file = max((len(v) for v in file_dates.values()), default=0)
    max_folder = max(folder_weight.values(), default=0.0)
    total_file = sum(len(v) for v in file_dates.values())
    folder_label = posixpath.basename(folder_dir) + "/"

    candidates = []
    for email, (_, name) in names.items():
        dates = file_dates.get(email, [])
        n_file = len(dates)
        last_file = max(dates) if dates else None
        frequency = n_file / max_file if max_file else 0.0
        recency = _decay(_age_days(last_file, now)) if last_file else 0.0
        folder = folder_weight.get(email, 0.0) / max_folder if max_folder else 0.0
        score = W_FREQUENCY * frequency + W_RECENCY * recency + W_FOLDER * folder
        last_repo = last_activity(email)
        if last_file:
            file_part = (
                f"{n_file} of {total_file} commits on this page "
                f"(last {int(_age_days(last_file, now))} days ago)"
            )
        else:
            file_part = "no commits on this page"
        n_folder = folder_count.get(email, 0)
        candidates.append(
            CandidateScore(
                name=name,
                email=email,
                score=score,
                frequency=frequency,
                recency=recency,
                folder=folder,
                file_commits=n_file,
                folder_commits=n_folder,
                last_file_commit=last_file.date() if last_file else None,
                last_repo_commit=last_repo.date() if last_repo else None,
                explanation=f"{file_part}; {n_folder} commit{'s' if n_folder != 1 else ''} on other pages in {folder_label}",
            )
        )

    candidates.sort(key=lambda c: (-c.score, c.email))
    if eligibility:
        for c in candidates:
            c.user_id, c.ineligible_reason = eligibility(c.email)
            c.eligible = c.ineligible_reason is None
    eligible = [c for c in candidates if c.eligible]
    ranking = Ranking(repo_path, candidates[:MAX_CANDIDATES])

    if not eligible:
        ranking.low_confidence = True
        ranking.low_confidence_reason = "no eligible writer among the ranked candidates"
        return ranking
    if eligible[0] not in ranking.candidates:  # keep the top eligible writer visible
        ranking.candidates[-1] = eligible[0]
    top = eligible[0]
    if len(eligible) > 1 and top.score - eligible[1].score <= CLOSE_SECOND_MARGIN:
        second = eligible[1]
        if second not in ranking.candidates:
            ranking.candidates.append(second)
        ranking.low_confidence = True
        ranking.low_confidence_reason = (
            f"close second: {second.name} scored {second.score:.2f} vs {top.score:.2f}"
        )
    else:
        last = last_activity(top.email)
        if last is None or _age_days(last, now) > INACTIVE_AFTER_DAYS:
            ranking.low_confidence = True
            ranking.low_confidence_reason = (
                f"{top.name} has no commits anywhere in the last {INACTIVE_AFTER_DAYS} days"
            )
    return ranking
