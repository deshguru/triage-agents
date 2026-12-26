"""How a run starts: a feedback item in the tracker, and a fixed message that names it."""

from __future__ import annotations

import json
from pathlib import Path

from docs_triage.clients.tracker import MockTrackerClient
from docs_triage.config import Settings


def trigger_message(item_id: str) -> str:
    return f"Please triage feedback item {item_id}"


def analysis_message(item_id: str) -> str:
    return f"Don't change anything, just tell me who should own {item_id}."


def load_scenario(name_or_number: str, scenarios_dir: Path) -> dict:
    """Load a scenario by number (``1``), case (``s1``, ``e2``) or full name."""
    files = sorted(scenarios_dir.glob("*.json"))
    key = name_or_number.strip().lower().removesuffix(".json")
    if key.isdigit():
        key = f"s{key}"
    for f in files:
        if key in (f.stem, f.stem.split("-", 1)[0]):
            return json.loads(f.read_text(encoding="utf-8"))
    available = ", ".join(f.stem for f in files)
    raise SystemExit(f"Unknown scenario {name_or_number!r}. Available: {available}")


def create_feedback_item(settings: Settings, scenario: dict) -> str:
    """Put the reader's feedback in the tracker as a New, unassigned item. Returns its id."""
    page = scenario["page_url"].rstrip("/").rsplit("/", 1)[-1]
    return MockTrackerClient(settings.tracker_db).create_feedback_item(
        title=f"Feedback on {page}",
        page_url=scenario["page_url"],
        rating=scenario["rating"],
        comment=scenario["comment"],
        submitter_email=scenario["submitter_email"],
    )
