"""Map a published docs page URL to its Markdown source path in the docs repo.

https://docs.acme.example/<product>/<section...>/<page>  ->  <product>/<section...>/<page>.md
"""

from __future__ import annotations

import posixpath
import re
from urllib.parse import urlsplit

DOCS_HOST = "docs.acme.example"

# Plain slugs only. This also keeps ".." out, so a URL can never point outside the docs folder.
_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


def url_to_repo_path(page_url: str) -> str:
    """The page's path in the docs repo. Raises ``ValueError`` if this isn't a docs page URL."""
    parts = urlsplit(page_url.strip())
    if parts.scheme not in ("http", "https") or parts.hostname != DOCS_HOST:
        raise ValueError(f"Not a {DOCS_HOST} page URL: {page_url!r}")
    segments = [s for s in parts.path.split("/") if s]
    if len(segments) < 3 or not all(_SLUG.fullmatch(s) for s in segments):
        raise ValueError(f"Expected /<product>/<section>/<page>, got {parts.path!r}")
    return "/".join(segments) + ".md"


def repo_dir(repo_path: str) -> str:
    return posixpath.dirname(repo_path)
