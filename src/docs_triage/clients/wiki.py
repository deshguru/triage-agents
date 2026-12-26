"""The team wiki. Its team page lists the writers and manager for each product, and the current
feedback triager. People keep it up to date by hand, so it can be wrong."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

TEAM_PAGE = "documentation-team"


class Wiki(Protocol):
    def get_page(self, slug: str = TEAM_PAGE) -> str:
        """The page as Markdown. Real: GET /wiki/api/pages/{slug}?format=markdown"""
        ...


class MockWikiClient:
    """Serves Markdown files from a folder."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def get_page(self, slug: str = TEAM_PAGE) -> str:
        return (self.root / f"{slug}.md").read_text(encoding="utf-8")
