import pytest

from docs_triage.clients.docs_site import MockDocsSiteClient
from docs_triage.clients.wiki import TEAM_PAGE, MockWikiClient

URL = "https://docs.acme.example/product/dir/page"


@pytest.fixture
def docs(tmp_path):
    root = tmp_path / "docs_site"
    (root / "product/dir").mkdir(parents=True)
    (root / "product/dir/page.md").write_text("# Page\n\nBody")
    return MockDocsSiteClient(root)


def test_fetch_page_maps_url(docs):
    assert docs.fetch_page(URL) == "# Page\n\nBody"


def test_fetch_page_missing_returns_none(docs):
    assert docs.fetch_page(URL.replace("page", "missing")) is None


def test_fetch_page_bad_url_raises(docs):
    with pytest.raises(ValueError):
        docs.fetch_page("https://other.example/x")


def test_wiki_reads_pages_by_slug(tmp_path):
    assert TEAM_PAGE == "documentation-team"
    (tmp_path / "documentation-team.md").write_text("# Team")
    (tmp_path / "other.md").write_text("# Other")
    wiki = MockWikiClient(tmp_path)
    assert wiki.get_page() == "# Team" and wiki.get_page("other") == "# Other"
