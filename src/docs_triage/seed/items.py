"""The backlog before any demo: items that have already been triaged.

None has status New. New items are created by the web app and by scripts/new_feedback.py.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from docs_triage.seed import people as p

DOCS = "https://docs.acme.example"
POSITIVE_RESOLUTION = "No action needed - positive feedback"

# Ingrid took over the triage rotation from Kenji. Older items mention Kenji.
CURRENT_TRIAGER_SINCE_DAYS = 25


def page_url(product: str, section: str, page: str) -> str:
    return f"{DOCS}/{product}/{section}/{page}"


@dataclass
class SeedItem:
    id: str
    url: str
    rating: str
    comment: str
    submitter: str
    created_days: float
    status: str  # Assigned | In Progress | Closed
    assignee: str | None = None
    resolution: str | None = None
    triaged_by: str = p.AGENT  # who did the triage (the agent, or a human when it was down)
    note: str | None = None  # the triage comment; generated if None
    extra_followers: list[str] = field(default_factory=list)


def _title(url: str) -> str:
    return "Feedback on " + url.rsplit("/", 1)[-1]


def background_items() -> list[SeedItem]:
    return [
        SeedItem(
            "FB-24790",
            page_url(p.WORKFLOWS, "publishing", "publish-a-workflow"),
            "down",
            "Step 3 says to pick a stage, but the menu is called Environment in the current release.",
            "k.osei@harborline-insurance.example",
            1,
            "Assigned",
            p.AHMED,
            triaged_by=p.INGRID,
            note="Assigning to @Ahmed Saleh: the triage agent was down this morning, so I triaged "
            "this by hand.",
        ),
        SeedItem(
            "FB-24791",
            page_url(p.ANALYTICS, "alerts", "alert-channels"),
            "down",
            "Nothing about signing webhook requests. We had to ask support how to verify them.",
            "it-reporting@lakeside-bank.example",
            40,
            "In Progress",
            p.PRIYA,
        ),
        SeedItem(
            "FB-24792",
            page_url(p.DATA_PLATFORM, "access-control", "assign-roles"),
            "up",
            "Clearest explanation of roles I've found. Thanks!",
            "dev.team@northgate-telecom.example",
            35,
            "Closed",
            resolution=POSITIVE_RESOLUTION,
        ),
        SeedItem(
            "FB-24793",
            page_url(p.MESSAGING, "templates", "create-a-template"),
            "down",
            "The screenshots still show the old editor.",
            "s.ibrahim@fernwood-utilities.example",
            28,
            "In Progress",
            p.AMARA,
        ),
        SeedItem(
            "FB-24794",
            page_url(p.BILLING, "taxes", "set-up-tax-rates"),
            "down",
            "Step 5 refers to a tax wizard that I can't find in 2026.1.",
            "finance-admins@corbel-logistics.example",
            21,
            "Assigned",
            p.LUIS,
        ),
        SeedItem(
            "FB-24795",
            page_url(p.ANALYTICS, "exploration", "forecasts"),
            "down",
            "Which version introduced the new forecast view? The page doesn't say.",
            "a.lindgren@meridian-cu.example",
            60,
            "Closed",
            p.ELENA,
            resolution="Fixed - version note added",
        ),
        # Scenario s8: assigned long ago to Marcus, who has since moved to Billing.
        SeedItem(
            "FB-24796",
            page_url(p.DATA_PLATFORM, "datasets", "configure-dataset-refresh"),
            "down",
            "It isn't clear when a dataset refreshes if I set both an interval and a condition.",
            "integration-team@pinecrest-mutual.example",
            430,
            "In Progress",
            p.MARCUS,
        ),
        SeedItem(
            "FB-24797",
            page_url(p.DATA_PLATFORM, "query-editor", "keyboard-shortcuts"),
            "down",
            "The link to the printable list goes to a 404.",
            "j.moreau@alder-retail.example",
            50,
            "Closed",
            p.KENJI,
            resolution="Fixed - link corrected",
        ),
        SeedItem(
            "FB-24798",
            page_url(p.WORKFLOWS, "connectors", "manage-credentials"),
            "up",
            "This saved me a support ticket. Great examples.",
            "automation@birchwood-health.example",
            45,
            "Closed",
            resolution=POSITIVE_RESOLUTION,
        ),
        SeedItem(
            "FB-24799",
            page_url(p.MESSAGING, "chat-widget", "chat-routing"),
            "down",
            "Routing chats to one particular team isn't explained at all.",
            "support-desk@quayside-energy.example",
            14,
            "Assigned",
            p.SOFIA,
        ),
        SeedItem(
            "FB-24800",
            page_url(p.BILLING, "payments", "payment-dashboard"),
            "down",
            "The dashboard filters described here are not in my version.",
            "r.patel@summit-equipment.example",
            12,
            "In Progress",
            p.NINA,
        ),
        SeedItem(
            "FB-24801",
            page_url(p.ANALYTICS, "dashboards", "dashboard-filters"),
            "down",
            "The example uses a field (customer_tier) that doesn't exist in the sample data.",
            "d.okon@westmere-financial.example",
            9,
            "Assigned",
            p.TOMASZ,
        ),
        SeedItem(
            "FB-24803",
            page_url(p.DATA_PLATFORM, "pipelines", "retry-failed-runs"),
            "down",
            "The difference between a retry and a rerun is confusing; customers keep asking me.",
            p.EMAIL[p.RAVI],
            7,
            "Assigned",
            p.HANNAH,
            extra_followers=[p.RAVI],
        ),
        SeedItem(
            "FB-24805",
            page_url(p.WORKFLOWS, "triggers", "webhook-triggers"),
            "up",
            "Great examples, exactly what I needed.",
            "m.costa@redfern-airlines.example",
            6,
            "Closed",
            resolution=POSITIVE_RESOLUTION,
        ),
        SeedItem(
            "FB-24807",
            page_url(p.MESSAGING, "channels", "set-up-email"),
            "down",
            "Typo in step 2: 'adress'.",
            "proofreader@tidewater-group.example",
            5,
            "Closed",
            p.AMARA,
            resolution="Fixed - typo corrected",
        ),
        # Scenario s7: triaged by hand this week while the agent was down.
        SeedItem(
            "FB-24809",
            page_url(p.ANALYTICS, "alerts", "alert-limits"),
            "down",
            "The examples use daily limits, but our email provider limits us per hour.",
            "reporting@harbourview-bank.example",
            2,
            "Assigned",
            p.PRIYA,
            triaged_by=p.INGRID,
            note="Assigning to @Priya Raman by hand: the triage agent was down this morning.",
        ),
        SeedItem(
            "FB-24812",
            page_url(p.ANALYTICS, "data-connections", "scheduled-imports"),
            "down",
            "How do I schedule an import to run hourly? Only daily is shown.",
            "data-eng@ashgrove-insurance.example",
            3,
            "Assigned",
            p.ELENA,
        ),
        SeedItem(
            "FB-24816",
            page_url(p.BILLING, "subscriptions", "change-a-plan"),
            "down",
            "What happens to an unused discount when I change the plan?",
            "billing-ops@kestrel-manufacturing.example",
            1,
            "Assigned",
            p.MARCUS,
        ),
    ]


def triager_at(days_ago: float) -> str:
    return p.INGRID if days_ago <= CURRENT_TRIAGER_SINCE_DAYS else p.KENJI


def default_note(item: SeedItem) -> tuple[str, list[str]]:
    """The agent-style triage comment and its mentions."""
    triager = triager_at(item.created_days)
    if item.assignee is None:  # positive feedback
        body = (
            f'Thanks passed on to the page owner: "{item.comment}". '
            f"Closing - no action needed. cc @{p.NAME[triager]}"
        )
        return body, [triager]
    who = p.NAME[item.assignee]
    body = (
        f"**Summary:** {item.comment}\n"
        f"**Suggested fix:**\n- Review the reported section and update it.\n"
        f"**Why you:** most recent and most frequent commits on this page.\n"
        f"**Confidence:** High\n"
        f"@{who} cc @{p.NAME[triager]} (triage review)"
    )
    return body, [item.assignee, triager]


def item_title(item: SeedItem) -> str:
    return _title(item.url)


def at(now: datetime, days_ago: float, plus_hours: float = 0) -> str:
    when = min(
        now - timedelta(days=days_ago) + timedelta(hours=plus_hours), now - timedelta(minutes=30)
    )
    return when.isoformat(timespec="seconds")
