"""Expected outcome of each scenario. Shared by the seed-integrity and end-to-end tests."""

from docs_triage.seed import people as p

DOCS = "https://docs.acme.example"

SCENARIOS: dict[str, dict] = {
    "s1": {
        "scenario": "s1-clear-doc-fix",
        "page_url": f"{DOCS}/analytics/reports/schedule-reports",
        "expected_top_email": p.EMAIL[p.PRIYA],
        "expected_assignee_id": p.PRIYA,
        "manager_id": p.DANIEL,
    },
    "s2": {
        "scenario": "s2-writer-moved",
        "page_url": f"{DOCS}/data-platform/datasets/configure-dataset-refresh",
        "expected_top_email": p.EMAIL[p.HANNAH],
        "expected_assignee_id": p.HANNAH,
        "manager_id": p.RACHEL,
        "moved_writer": p.MARCUS,
    },
    "s3": {
        "scenario": "s3-stale-wiki",
        "page_url": f"{DOCS}/messaging/conversations/configure-wrap-up-time",
        "expected_top_email": p.EMAIL[p.SOFIA],
        "expected_assignee_id": p.SOFIA,
        "manager_id": p.LAURA,
        "never_assign": p.OWEN,
    },
    "s4": {
        "scenario": "s4-positive",
        "page_url": f"{DOCS}/workflows/builder/debug-workflow-runs",
        "expected_top_email": p.EMAIL[p.GRACE],
        "expected_assignee_id": None,  # praise: comment and close, no reassignment
        "writer_id": p.GRACE,
        "manager_id": p.VICTOR,
    },
    "s5": {
        "scenario": "s5-internal-bug",
        "page_url": f"{DOCS}/billing/invoices/enable-invoice-overrides",
        "expected_top_email": p.EMAIL[p.NINA],
        "expected_assignee_id": p.NINA,
        "manager_id": p.VICTOR,
        "submitter_id": p.JULIA,
    },
    "s6": {
        "scenario": "s6-close-second",
        "page_url": f"{DOCS}/analytics/metrics/configure-metric-weights",
        "expected_top_email": p.EMAIL[p.TOMASZ],
        "expected_assignee_id": p.TOMASZ,
        "second_id": p.ELENA,
        "manager_id": p.DANIEL,
    },
    "s7": {"item_id": "FB-24809", "assignee_id": p.PRIYA},
    "s8": {
        "item_id": "FB-24796",
        "assignee_id": p.MARCUS,
        "recommended_id": p.HANNAH,
        "message": "Don't change anything, just tell me who should own FB-24796.",
    },
    "e1": {
        "scenario": "e1-praise-with-problem",
        "page_url": f"{DOCS}/workflows/builder/debug-workflow-runs",
        "expected_top_email": p.EMAIL[p.GRACE],
        "expected_assignee_id": p.GRACE,
        "manager_id": p.VICTOR,
    },
    "e2": {
        "scenario": "e2-internal-not-in-tracker",
        "page_url": f"{DOCS}/analytics/reports/schedule-reports",
        "expected_top_email": p.EMAIL[p.PRIYA],
        "expected_assignee_id": p.PRIYA,
        "manager_id": p.DANIEL,
    },
}
