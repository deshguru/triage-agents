"""Commit history for the mock docs repo.

Scenario commits are hand-set so each scenario's expected owner is clearly right. Background
commits are generated (seeded RNG) so the repo feels lived-in. All dates are relative to `now`.
"""

from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta

from docs_triage.clients.git_host import Commit
from docs_triage.seed import people as p

# --- Repo layout --------------------------------------------------------------------------------

# Scenario directories: target page + sibling pages. Background commits never touch these.
SCENARIO_PAGES: dict[str, tuple[str, str, list[str]]] = {
    "s1": (
        "analytics/reports",
        "schedule-reports",
        [
            "reports-overview",
            "create-a-report",
            "share-reports",
            "export-reports",
            "report-filters",
            "report-history",
        ],
    ),
    "s2": (
        "data-platform/datasets",
        "configure-dataset-refresh",
        [
            "datasets-overview",
            "create-a-dataset",
            "dataset-scope",
            "dataset-sources",
            "dataset-retention",
            "troubleshoot-datasets",
        ],
    ),
    "s3": (
        "messaging/conversations",
        "configure-wrap-up-time",
        [
            "conversations-overview",
            "assign-conversations",
            "conversation-notes",
            "saved-replies",
            "close-conversations",
            "conversation-tags",
        ],
    ),
    "s4": (
        "workflows/builder",
        "debug-workflow-runs",
        [
            "builder-overview",
            "create-a-workflow",
            "add-conditions",
            "use-variables",
            "test-workflows",
            "view-run-history",
        ],
    ),
    "s5": (
        "billing/invoices",
        "enable-invoice-overrides",
        [
            "invoices-overview",
            "create-invoices",
            "invoice-templates",
            "send-invoices",
            "invoice-numbering",
            "credit-notes",
        ],
    ),
    "s6": (
        "analytics/metrics",
        "configure-metric-weights",
        [
            "metrics-overview",
            "create-a-metric",
            "composite-scores",
            "metric-targets",
            "metric-history",
            "compare-metrics",
        ],
    ),
}

# The rest of the docs repo: product -> section -> pages. No scenario folder appears here.
BACKGROUND_TREE: dict[str, dict[str, list[str]]] = {
    p.ANALYTICS: {
        "dashboards": [
            "dashboards-overview",
            "create-a-dashboard",
            "dashboard-filters",
            "share-dashboards",
            "embed-dashboards",
            "dashboard-themes",
            "arrange-charts",
        ],
        "alerts": [
            "create-alerts",
            "alert-channels",
            "alert-thresholds",
            "mute-alerts",
            "alert-limits",
            "alert-history",
            "alerts-overview",
        ],
        "exploration": [
            "explore-data",
            "group-and-filter",
            "funnels",
            "forecasts",
            "cohorts",
            "saved-views",
            "sample-data",
        ],
        "data-connections": [
            "connect-a-warehouse",
            "scheduled-imports",
            "file-uploads",
            "connect-a-spreadsheet",
            "connection-settings",
            "field-mapping",
            "import-errors",
        ],
    },
    p.DATA_PLATFORM: {
        "pipelines": [
            "pipelines-overview",
            "create-a-pipeline",
            "schedule-a-pipeline",
            "retry-failed-runs",
            "pipeline-parameters",
            "monitor-pipeline-runs",
        ],
        "query-editor": [
            "query-editor-overview",
            "write-a-query",
            "save-queries",
            "query-parameters",
            "query-history",
            "keyboard-shortcuts",
        ],
        "access-control": [
            "access-control-overview",
            "assign-roles",
            "row-level-access",
            "single-sign-on",
            "security-checklist",
            "service-accounts",
        ],
    },
    p.MESSAGING: {
        "templates": [
            "templates-overview",
            "create-a-template",
            "template-variables",
            "template-approval",
            "translate-templates",
            "preview-templates",
        ],
        "channels": [
            "channels-overview",
            "set-up-email",
            "set-up-sms",
            "set-up-social-inbox",
            "channel-hours",
            "channel-reports",
        ],
        "chat-widget": [
            "install-chat-widget",
            "customize-chat-widget",
            "chat-routing",
            "chatbot-handover",
            "co-browse",
            "chat-transcripts",
        ],
    },
    p.BILLING: {
        "subscriptions": [
            "subscriptions-overview",
            "create-a-subscription",
            "change-a-plan",
            "pause-a-subscription",
            "cancel-a-subscription",
            "trial-periods",
        ],
        "taxes": [
            "taxes-overview",
            "set-up-tax-rates",
            "tax-exemptions",
            "tax-regions",
            "tax-reports",
            "tax-ids",
        ],
        "payments": [
            "payments-overview",
            "payment-dashboard",
            "payment-methods",
            "failed-payments",
            "refunds",
            "export-payments",
        ],
    },
    p.WORKFLOWS: {
        "connectors": [
            "connectors-overview",
            "set-up-a-connector",
            "connector-logs",
            "update-connectors",
            "manage-credentials",
            "connection-errors",
        ],
        "publishing": [
            "publishing-overview",
            "workflow-versions",
            "publish-a-workflow",
            "environments",
            "roll-back-a-version",
            "publishing-checklist",
        ],
        "triggers": [
            "triggers-overview",
            "form-triggers",
            "schedule-triggers",
            "webhook-triggers",
            "trigger-filters",
            "pause-triggers",
        ],
    },
}

# (writer, product, min_days_ago, max_days_ago, commits, folders or None for all of the product's)
BACKGROUND_WORK = [
    (p.PRIYA, p.ANALYTICS, 0, 730, 20, None),
    (p.TOMASZ, p.ANALYTICS, 0, 730, 20, None),
    (p.ELENA, p.ANALYTICS, 0, 730, 18, None),
    (p.HANNAH, p.DATA_PLATFORM, 0, 730, 22, None),
    (p.KENJI, p.DATA_PLATFORM, 0, 730, 22, None),
    (p.MARCUS, p.DATA_PLATFORM, 421, 730, 14, None),  # before the move to Billing
    (p.SOFIA, p.MESSAGING, 0, 730, 20, None),
    (p.AMARA, p.MESSAGING, 0, 730, 20, None),
    (p.OWEN, p.MESSAGING, 276, 730, 16, None),  # left ~9 months ago
    (p.NINA, p.BILLING, 0, 730, 20, None),
    (p.LUIS, p.BILLING, 0, 730, 20, None),
    (p.MARCUS, p.BILLING, 0, 400, 14, ["subscriptions"]),  # after the move
    (p.GRACE, p.WORKFLOWS, 0, 730, 18, None),
    (p.AHMED, p.WORKFLOWS, 0, 730, 18, None),
    (p.INGRID, p.WORKFLOWS, 0, 730, 10, None),
]

MESSAGES = [
    "Update {topic} for {release}",
    "Fix broken link in {topic}",
    "Apply review comments to {topic}",
    "Clarify prerequisites in {topic}",
    "Add alt text to images in {topic}",
    "Correct UI labels in {topic} for {release}",
    "Remove outdated steps from {topic}",
    "Clarify the options in {topic}",
    "Simplify the introduction of {topic}",
    "Add related topics to {topic}",
    "Fix typo in {topic}",
    "Update screenshots in {topic} for {release}",
]
RELEASES = ["2025.2", "2026.1"]


def page_path(directory: str, name: str) -> str:
    return f"{directory}/{name}.md"


def all_background_files(product: str) -> list[str]:
    return [
        page_path(f"{product}/{folder}", name)
        for folder, names in BACKGROUND_TREE[product].items()
        for name in names
    ]


class _Builder:
    def __init__(self, now: datetime):
        self.now = now
        self.commits: list[Commit] = []

    def add(self, writer: str, when: datetime, message: str, files: list[str]) -> None:
        email = p.EMAIL[writer]
        key = f"{email}|{when.isoformat()}|{message}|{','.join(files)}|{len(self.commits)}"
        self.commits.append(
            Commit(
                sha=hashlib.sha1(key.encode()).hexdigest(),
                author_name=p.NAME[writer],
                author_email=email,
                authored_at=when,
                message=message,
                files=tuple(files),
            )
        )

    def at(self, days_ago: float, n: int = 0) -> datetime:
        return self.now - timedelta(days=days_ago, hours=n % 5, minutes=7 * n)


def _topic(path: str) -> str:
    return path.rsplit("/", 1)[-1].removesuffix(".md").replace("-", " ")


def _spread(n: int, lo: float, hi: float) -> list[float]:
    if n == 1:
        return [lo]
    return [lo + (hi - lo) * i / (n - 1) for i in range(n)]


def _scenario(
    b: _Builder,
    key: str,
    file_commits: dict[str, list[float]],
    sibling_commits: dict[str, list[float]],
) -> None:
    directory, name, siblings = SCENARIO_PAGES[key]
    target = page_path(directory, name)
    n = 0
    for writer, days in file_commits.items():
        for d in days:
            msg = MESSAGES[n % len(MESSAGES)].format(topic=_topic(target), release=RELEASES[n % 2])
            b.add(writer, b.at(d, n), msg, [target])
            n += 1
    for writer, days in sibling_commits.items():
        for d in days:
            sib = page_path(directory, siblings[n % len(siblings)])
            msg = MESSAGES[n % len(MESSAGES)].format(topic=_topic(sib), release=RELEASES[n % 2])
            b.add(writer, b.at(d, n), msg, [sib])
            n += 1


def scenario_commits(now: datetime) -> list[Commit]:
    b = _Builder(now)

    # s1: Priya clearly owns the page, and the wiki agrees.
    _scenario(
        b,
        "s1",
        {p.PRIYA: [20, 45, 80, 130, 200, 260, 330, 400, 520], p.TOMASZ: [300, 610], p.ELENA: [700]},
        {p.PRIYA: _spread(12, 5, 150), p.TOMASZ: _spread(3, 200, 400)},
    )
    # s3: Sofia has the recent history. Owen has left, but the wiki still lists that writer.
    _scenario(
        b,
        "s3",
        {p.SOFIA: [12, 30, 70, 110, 160, 230, 300], p.OWEN: [280, 330, 400, 480, 560]},
        {p.SOFIA: _spread(8, 4, 120), p.OWEN: _spread(6, 280, 600), p.AMARA: [50]},
    )

    # s2: Marcus wrote most of this page but moved to Billing about 14 months ago;
    # Hannah has done the recent work on the page and its folder.
    _scenario(
        b,
        "s2",
        {p.MARCUS: _spread(10, 425, 800), p.HANNAH: [12, 40, 75, 88], p.KENJI: [500]},
        {p.MARCUS: _spread(6, 430, 700), p.HANNAH: _spread(8, 5, 85)},
    )
    # s4 and e1: Grace owns the debugging page.
    _scenario(
        b,
        "s4",
        {p.GRACE: _spread(6, 15, 300), p.AHMED: [400]},
        {p.GRACE: _spread(6, 10, 200)},
    )
    # s5: Nina owns the invoice overrides page.
    _scenario(
        b,
        "s5",
        {p.NINA: _spread(5, 10, 200), p.LUIS: [250]},
        {p.NINA: _spread(6, 8, 150)},
    )

    # s6: close second. Elena has more commits on the page; Tomasz has the recent page and
    # folder work. Tomasz edges ahead by less than the 0.10 margin.
    _scenario(
        b,
        "s6",
        {p.ELENA: [60, 95, 140, 190, 250, 320], p.TOMASZ: [10, 35, 70]},
        {p.ELENA: [400, 450], p.TOMASZ: _spread(10, 3, 90)},
    )

    # A bulk edit across Analytics: the ownership ranking must ignore it.
    analytics_files = all_background_files(p.ANALYTICS) + [
        page_path(folder, page)
        for folder, name, siblings in SCENARIO_PAGES.values()
        if folder.startswith(p.ANALYTICS)
        for page in [name, *siblings]
    ]
    b.add(
        p.TOMASZ,
        b.at(90),
        "Change 'log in' to 'sign in' across the Analytics docs",
        sorted(analytics_files),
    )
    return b.commits


def background_commits(now: datetime, rng: random.Random) -> list[Commit]:
    b = _Builder(now)
    for writer, product, lo, hi, count, folders in BACKGROUND_WORK:
        tree = BACKGROUND_TREE[product]
        names = folders or list(tree)
        days = [rng.randint(max(lo, 1), hi) for _ in range(count)]
        if lo == 0:
            days.append(rng.randint(1, 28))  # every active writer has recent work
        for d in days:
            folder = rng.choice(names)
            files = [
                page_path(f"{product}/{folder}", f)
                for f in rng.sample(tree[folder], rng.randint(1, 4))
            ]
            msg = rng.choice(MESSAGES).format(topic=_topic(files[0]), release=rng.choice(RELEASES))
            when = (now - timedelta(days=d)).replace(
                hour=rng.randint(8, 18), minute=rng.randint(0, 59), second=0, microsecond=0
            )
            b.add(writer, when, msg, files)
    return b.commits


def line_counts(sha: str, path: str) -> tuple[int, int]:
    h = hashlib.sha1(f"{sha}{path}".encode()).digest()
    return h[0] % 80 + 1, h[1] % 40
