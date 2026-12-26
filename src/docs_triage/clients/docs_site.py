"""The published documentation site, docs.acme.example.

A real client would fetch the HTML page and convert it to Markdown before the model sees it, so
the mock serves Markdown files laid out like the docs repo.
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from docs_triage.urlmap import url_to_repo_path


class DocsSite(Protocol):
    def fetch_page(self, page_url: str) -> str | None:
        """The page as Markdown, or None if there's no such page. ValueError on a bad URL.

        Real: GET https://docs.acme.example/{product}/{section}/{page}, then HTML to Markdown.
        """
        ...


class MockDocsSiteClient:
    """Serves Markdown files from a folder."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def fetch_page(self, page_url: str) -> str | None:
        path = self.root / url_to_repo_path(page_url)
        return path.read_text(encoding="utf-8") if path.is_file() else None
